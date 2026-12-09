#!/usr/bin/env python3
"""Post-lift code-generation passes for the PPU lifter's output (port/recompiled).

The lifter's text plus patches/lifted-code*.patch stays the single source of truth. This script
reads that tree and writes an optimised copy of it to another directory (project/CMakeLists.txt's
DS_LIFT_OPT builds from the copy), so the patches never see the rewritten text and
patch_sync.py's in-place update of port/recompiled keeps working.

Passes (all on by default; --passes a,b,c picks):
  drain  DRAIN_TRAMPOLINE after a call is one test of the thread-local trampoline pointer, with the
         loop out of line (ppu_drain_slow). The debug TOC-register check the patches added after
         every call is compiled only with -DDS_TOC_CHECK.
  mem    guest loads and stores test one byte of a 4 KB page-class table (runtime ppu_pgcls) instead of
         the per-function memory-model snapshot, range compare, poll-word compare, watch globals and
         SPU-reservation bitmap the lifter emits (ppu_recomp.h's ppu_mm). The out-of-line accessors
         still handle every access the table turns away, so behaviour is the same.
  so     XER.SO is never set in this code (no mtxer, no overflow-enabled op), so the `| (xer >> 31 & 1)`
         term of every compare's CR value is dropped.
  cs     the `vm_write64(r1+off, rN)` register-save stores the lifter's callee-saved pass (`_cs_N`
         locals) left dead: the slot is never read again in that function, the function has no tail
         into another fragment, and its restores all use `_cs_N`.
  noalias  each lifted function takes `ppu_context* __restrict ctx`: guest memory is a different object from
         the context, so a guest store no longer forces the registers it follows to be reloaded.
  cr     a compare that only feeds a conditional branch in the same function is compared directly
         instead of through a CR field in memory, and its `ctx->cr` store is dropped when the field is
         dead under the PowerPC ABI (CR0, CR1, CR5-7 are dead at calls and returns; CR2-4 are live at
         returns; trampoline tails, switches and the few functions that read a volatile field before
         writing it see all fields).

usage: lift_opt.py <src_dir> <dst_dir> [--passes drain,mem,so,cs,cr,noalias] [-j N]
"""
import argparse
import glob
import os
import re
import sys
from multiprocessing import Pool

ALL_PASSES = ('drain', 'mem', 'so', 'cs', 'cr', 'noalias')

# ---------------------------------------------------------------------------------------------
# ppu_recomp.h: the memory model
# ---------------------------------------------------------------------------------------------

MEM_START = 'typedef struct ppu_mm {'
MEM_END = '/* Outside a lifted function: a fresh copy per access. */'

MEM_V2 = r'''/* lift_opt.py memory model v2. One byte per 4 KB guest page (ppu_pgcls, runtime/ppu/ppu_loader.cpp)
 * says whether the page's loads (bit 0) and stores (bit 1) must take the out-of-line vm_read* /
 * vm_write*: the null page, the raw SPU windows, past the end of the mapping, the gcm ref-poll word's
 * page, every page while a diagnostic is armed, and each page holding a line an SPU reserved.
 * An access is then one shift, one byte test and the load or store itself. */
extern "C" uint8_t ppu_pgcls[1u << 20];
typedef struct ppu_mm { uint8_t* vb; } ppu_mm;
static inline ppu_mm ppu_mm_take(void)
{
    ppu_mm m;
    m.vb = vm_base;
    return m;
}
static inline int vm_mm_ok(const ppu_mm* m, uint32_t ea, uint32_t n)
{
    (void)m; (void)n;
    return !(ppu_pgcls[ea >> 12] & 1u);
}
static inline int vm_mm_st_ok(const ppu_mm* m, uint32_t ea, uint32_t n)
{
    (void)m; (void)n;
    return !(ppu_pgcls[ea >> 12] & 2u);
}
static inline uint8_t vm_read8_mm(const ppu_mm* m, uint64_t a)
{
    const uint32_t ea = (uint32_t)a;
    if (__builtin_expect(vm_mm_ok(m, ea, 1), 1)) return __atomic_load_n(m->vb + ea, __ATOMIC_RELAXED);
    return vm_read8(a);
}
static inline uint16_t vm_read16_mm(const ppu_mm* m, uint64_t a)
{
    const uint32_t ea = (uint32_t)a;
    if (__builtin_expect(vm_mm_ok(m, ea, 2), 1))
        return __builtin_bswap16(__atomic_load_n((const uint16_t*)(m->vb + ea), __ATOMIC_RELAXED));
    return vm_read16(a);
}
static inline uint32_t vm_read32_mm(const ppu_mm* m, uint64_t a)
{
    const uint32_t ea = (uint32_t)a;
    if (__builtin_expect(vm_mm_ok(m, ea, 4), 1))
        return __builtin_bswap32(__atomic_load_n((const uint32_t*)(m->vb + ea), __ATOMIC_RELAXED));
    return vm_read32(a);
}
static inline uint64_t vm_read64_mm(const ppu_mm* m, uint64_t a)
{
    const uint32_t ea = (uint32_t)a;
    if (__builtin_expect(vm_mm_ok(m, ea, 8), 1))
        return __builtin_bswap64(__atomic_load_n((const uint64_t*)(m->vb + ea), __ATOMIC_RELAXED));
    return vm_read64(a);
}
static inline void vm_write8_mm(const ppu_mm* m, uint64_t a, uint8_t v)
{
    const uint32_t ea = (uint32_t)a;
    if (__builtin_expect(vm_mm_st_ok(m, ea, 1), 1)) { __atomic_store_n(m->vb + ea, v, __ATOMIC_RELAXED); return; }
    vm_write8(a, v);
}
static inline void vm_write16_mm(const ppu_mm* m, uint64_t a, uint16_t v)
{
    const uint32_t ea = (uint32_t)a;
    if (__builtin_expect(vm_mm_st_ok(m, ea, 2), 1)) {
        __atomic_store_n((uint16_t*)(m->vb + ea), __builtin_bswap16(v), __ATOMIC_RELAXED); return; }
    vm_write16(a, v);
}
static inline void vm_write32_mm(const ppu_mm* m, uint64_t a, uint32_t v)
{
    const uint32_t ea = (uint32_t)a;
    if (__builtin_expect(vm_mm_st_ok(m, ea, 4), 1)) {
        __atomic_store_n((uint32_t*)(m->vb + ea), __builtin_bswap32(v), __ATOMIC_RELAXED); return; }
    vm_write32(a, v);
}
static inline void vm_write64_mm(const ppu_mm* m, uint64_t a, uint64_t v)
{
    const uint32_t ea = (uint32_t)a;
    if (__builtin_expect(vm_mm_st_ok(m, ea, 8), 1)) {
        __atomic_store_n((uint64_t*)(m->vb + ea), __builtin_bswap64(v), __ATOMIC_RELAXED); return; }
    vm_write64(a, v);
}
/* lvx / stvx: the quadword at ea (already & ~15) as two single-copy-atomic doublewords in guest byte
 * order, from the function's own copy of vm_base (the global is reloaded after every store). */
static inline void vm_raw_ld16_mm(const ppu_mm* m, void* dst, uint64_t ea)
{
    const uint64_t* p = (const uint64_t*)(m->vb + (uint32_t)ea);
    const uint64_t lo = __atomic_load_n(p, __ATOMIC_RELAXED), hi = __atomic_load_n(p + 1, __ATOMIC_RELAXED);
    memcpy(dst, &lo, 8); memcpy((uint8_t*)dst + 8, &hi, 8);
}
static inline void vm_raw_st16_mm(const ppu_mm* m, uint64_t ea, const void* src)
{
    uint64_t lo, hi;
    memcpy(&lo, src, 8); memcpy(&hi, (const uint8_t*)src + 8, 8);
    uint64_t* p = (uint64_t*)(m->vb + (uint32_t)ea);
    __atomic_store_n(p, lo, __ATOMIC_RELAXED); __atomic_store_n(p + 1, hi, __ATOMIC_RELAXED);
}
'''


def opt_header(text):
    a = text.find(MEM_START)
    b = text.find(MEM_END)
    if a < 0 or b < 0 or b < a:
        raise SystemExit('lift_opt: ppu_recomp.h has no ppu_mm block to replace (lifter output changed?)')
    return text[:a] + MEM_V2 + text[b:]


# ---------------------------------------------------------------------------------------------
# chunk files
# ---------------------------------------------------------------------------------------------

DRAIN_RE = re.compile(
    r'#define DRAIN_TRAMPOLINE\(ctx\) do \{ \\\n'
    r'    while \(g_trampoline_fn\) \{ \\\n'
    r'        void\(\*_tf\)\(void\*\) = g_trampoline_fn; \\\n'
    r'        g_trampoline_fn = 0; \\\n'
    r'        _tf\(\(void\*\)\(ctx\)\); \\\n'
    r'    \} \\\n'
    r'(?P<toc>    \{ const uint32_t _toc_r2 = .*?\} \\\n)?'
    r'\} while\(0\)\n')

DRAIN_NEW = '''extern "C" void ppu_drain_slow(void*);
#ifdef DS_TOC_CHECK
#define DRAIN_TRAMPOLINE(ctx) do { \\
    if (__builtin_expect(g_trampoline_fn != 0, 0)) ppu_drain_slow((void*)(ctx)); \\
%s} while(0)
#else
#define DRAIN_TRAMPOLINE(ctx) do { \\
    if (__builtin_expect(g_trampoline_fn != 0, 0)) ppu_drain_slow((void*)(ctx)); \\
} while(0)
#endif
'''

# ---------------------------------------------------------------------------------------------
# per-function passes
# ---------------------------------------------------------------------------------------------

FDEF_RE = re.compile(r'^void (?:__attribute__\(\(weak\)\) )?(func_[0-9A-Fa-f]+)\(ppu_context\* ctx\) \{$')

# --- cs: dead callee-saved register spills ---------------------------------------------------
CS_DECL_RE = re.compile(r'^\s+uint64_t _cs_(\d+) = ctx->gpr\[\1\];$')
CS_REST_RE = re.compile(r'^\s+ctx->gpr\[(\d+)\] = _cs_\1;$')
CS_SAVE_RE = re.compile(r'^(\s+)vm_write64\(ctx->gpr\[1\] \+ (-?0x[0-9A-Fa-f]+|-?\d+), ctx->gpr\[(\d+)\]\);$')
R1_OFF_RE = re.compile(r'ctx->gpr\[1\] \+ (?:\(int64_t\)\()?(-?0x[0-9A-Fa-f]+|-?\d+)\)?')


STDU_RE = re.compile(r'vm_write64\(ctx->gpr\[1\] \+ (-0x[0-9A-Fa-f]+), ctx->gpr\[1\]\); ctx->gpr\[1\] \+= \1;')
R1_WRITE_RE = re.compile(r'ctx->gpr\[1\] (?:=|\+=|-=)(?!=)')
EPI_RE = re.compile(r'^\s*ctx->gpr\[1\] = ctx->gpr\[1\] \+ \(int64_t\)\((0x[0-9A-Fa-f]+|\d+)\);$')
ENDS_PROLOGUE_RE = re.compile(r'^loc_|goto |return|g_trampoline_fn|\(ctx\)|\(ctx,|, ctx\)|switch ')


def opt_cs(lines):
    """lines: the function's body lines (between the header and the closing brace).

    Drops `vm_write64(r1 + off, rN)` for a callee-saved rN when it is the register save of the frame the
    function itself builds: `off` is exactly the slot the PowerPC ABI gives rN (frame size - 8 * (32 - N)),
    the store sits in the straight-line prologue (before the first call, label, branch or return, so it
    is not an outgoing stack argument), the lifter already replaced every restore of rN with `_cs_N`,
    and nothing else in the function touches those 8 bytes."""
    decls = set()
    for l in lines:
        m = CS_DECL_RE.match(l)
        if m:
            decls.add(int(m.group(1)))
    if not decls:
        return lines
    for l in lines:
        # a tail into another fragment, or any indirect transfer, may continue in code that restores
        # these registers from the slots
        if 'g_trampoline_fn = ' in l or 'ps3_indirect_call' in l:
            return lines
    restored = set()
    frame = 0
    n_stdu = 0
    for l in lines:
        m = CS_REST_RE.match(l)
        if m:
            restored.add(int(m.group(1)))
        m = STDU_RE.search(l)
        if m:
            frame = -int(m.group(1), 0)
            n_stdu += 1
    if n_stdu > 1:
        return lines
    for l in lines:
        if STDU_RE.search(l):
            continue
        if R1_WRITE_RE.search(l):
            # the only other write to r1 allowed is the epilogue `r1 = r1 + frame`
            m = EPI_RE.search(l)
            if not m or int(m.group(1), 0) != frame:
                return lines
    saves = {}   # line index -> (offset, reg)
    for i, l in enumerate(lines):
        if ENDS_PROLOGUE_RE.search(l.strip()):
            break
        m = CS_SAVE_RE.match(l)
        if m:
            reg = int(m.group(3))
            off = int(m.group(2), 0)
            if 14 <= reg <= 31 and reg in decls and reg in restored and off == frame - 8 * (32 - reg):
                saves[i] = (off, reg)
    if not saves:
        return lines
    seen = []   # (line index, offset) of every r1-relative offset mentioned
    for i, l in enumerate(lines):
        if 'ctx->gpr[1]' not in l:
            continue
        for m in R1_OFF_RE.finditer(l):
            seen.append((i, int(m.group(1), 0)))
    drop = set()
    for i, (off, reg) in saves.items():
        # every other mention of an offset within 8 bytes (any access width), whatever its kind
        # (read, write, address taken), keeps the store
        if any(j != i and abs(o - off) < 8 for j, o in seen):
            continue
        drop.add(i)
    if not drop:
        return lines
    return [l for i, l in enumerate(lines) if i not in drop]


# --- cr: compare+branch fusion and dead CR stores ---------------------------------------------
CMP_RE = re.compile(
    r'^\{ (u?int(?:32|64)_t) a = (.+?); \1 b = (.+?); uint32_t cr_val = '
    r'\(\(a < b\) \? 8 : \(a > b\) \? 4 : 2\)(?: \| \(\(ctx->xer >> 31\) & 1u\))?; '
    r'ctx->cr = \(ctx->cr & ~\(0xFu << (\d+)\)\) \| \(cr_val << \4\); \}$')
OPERAND_RE = re.compile(r'^\((?:u?int(?:8|16|32|64)_t)\)(?:\((?:u?int(?:8|16|32|64)_t)\))?'
                        r'(?:ctx->gpr\[(\d+)\]|-?0x[0-9A-Fa-f]+|-?\d+)$')
FCMP_RE = re.compile(r'^\{ double a = .*cr_val = .*ctx->cr = \(ctx->cr & ~\(0xFu << (\d+)\)\) \| \(cr_val << \1\); \}$')
BR_RE = re.compile(r'^if \(\((!)?\(\(ctx->cr >> (\d+)\) & 1\)\)\) (?:goto (loc_[0-9A-Fa-f]+);|return;)$')
BR_RE2 = re.compile(r'^if \(\(\(ctx->cr >> (\d+)\) & 1\)\) (?:goto (loc_[0-9A-Fa-f]+);|return;)$')
GOTO_RE = re.compile(r'^goto (loc_[0-9A-Fa-f]+);$')
CALL_RE = re.compile(r'\(ctx\)|\(ctx,|, ctx\)')
GPR_WRITE_RE = re.compile(r'ctx->gpr\[(\d+)\]\s*(?:=|\+=|-=|\|=|&=|\^=|<<=|>>=|\*=)(?!=)')
GPR_ADDR_RE = re.compile(r'&ctx->gpr\[')
MFCR_RE = re.compile(r'^ctx->gpr\[\d+\] = ctx->cr(?: & 0x[0-9A-Fa-f]+u?)?;$')
CR_WHDR_RE = re.compile(r'ctx->cr = \(ctx->cr & (~\(0xFu << (\d+)\)|~?0x[0-9A-Fa-f]+u?)\) \|')
CR_RD_RE = re.compile(r'ctx->cr >> (?:\((\d+) - (\d+)\)|(\d+))')
ALLF = 0xFF
# field index f = (28 - shift) / 4: CR0 = f 0 ... CR7 = f 7. Volatile under the PowerPC ABI: CR0, CR1, CR5, CR6, CR7.
VOLATILE = 0b11100011
NONVOL = 0b00011100
CR6 = 1 << 6


def _fields_of_mask(m):
    ks = 0
    for f in range(8):
        if ((m >> (28 - 4 * f)) & 0xF) == 0:
            ks |= 1 << f
    return ks


def _cr_other(s):
    """A line that touches ctx->cr and is not a recognised compare or branch:
    (fields it fully overwrites, fields it reads, whether it writes ctx->cr in a way not modelled)."""
    kills, uses = 0, 0
    rest = s
    weird = False
    m = CR_WHDR_RE.search(rest)
    if m:
        t = m.group(1)
        if t.startswith('~(0xFu <<'):
            mask = ~(0xF << int(m.group(2))) & 0xFFFFFFFF
        elif t.startswith('~'):
            mask = ~int(t[1:].rstrip('u'), 16) & 0xFFFFFFFF
        else:
            mask = int(t.rstrip('u'), 16) & 0xFFFFFFFF
        kills = _fields_of_mask(mask)
        for f in range(8):
            # a nibble that is neither kept (0xF) nor cleared (0) is a partial write: forget everything
            if ((mask >> (28 - 4 * f)) & 0xF) not in (0, 0xF):
                return 0, ALLF, True
        rest = rest[:m.start()] + rest[m.end():]
    elif 'ctx->cr =' in rest or 'ctx->cr |=' in rest or 'ctx->cr &=' in rest or 'ctx->cr ^=' in rest:
        weird = True                       # single-bit CR logical ops and anything else: forget everything
        return 0, ALLF, True
    for mm in CR_RD_RE.finditer(rest):
        if mm.group(3) is not None:
            k = int(mm.group(3))
        else:
            k = int(mm.group(1)) - int(mm.group(2))
        uses |= 1 << ((31 - k) // 4)
    rest2 = CR_RD_RE.sub('', rest)
    if 'ctx->cr' in rest2:
        if re.search(r'ctx->cr\s*(?:=|\|=|&=|\^=|<<=|>>=)(?!=)', rest2):
            weird = True                   # a second write on the same line that is not modelled
        return kills, ALLF, weird
    return kills, uses, weird


class _Node:
    __slots__ = ('kind', 'line', 'f', 'T', 'A', 'B', 'regs', 'neg', 'bit', 'target', 'kills', 'uses',
                 'writes', 'exit_use', 'succ', 'fused', 'defs_in')

    def __init__(self, kind, line):
        self.kind = kind
        self.line = line
        self.f = self.T = self.A = self.B = None
        self.regs = ()
        self.neg = False
        self.bit = 0
        self.target = None
        self.kills = 0
        self.uses = 0
        self.writes = ()
        self.exit_use = 0
        self.succ = None
        self.fused = None
        self.defs_in = None


LABEL_RE = re.compile(r'^(loc_[0-9A-Fa-f]+):\s*(.*)$')
CALL_EXACT_RE = re.compile(r'^(?:ctx->lr = (?:0x[0-9A-Fa-f]+|\d+); )?(?:(func_[0-9A-Fa-f]+)|ps3_indirect_call)\(ctx\); DRAIN_TRAMPOLINE\(ctx\);$')
SYSCALL_RE = re.compile(r'^lv2_syscall\(ctx\);$')
PTAIL_RE = re.compile(r'^\{ g_trampoline_fn = \(void\(\*\)\(void\*\)\)func_[0-9A-Fa-f]+; return; \}$')
COND_GOTO_RE = re.compile(r'^if \(([^{};]*)\) goto (loc_[0-9A-Fa-f]+);$')
COND_RET_RE = re.compile(r'^if \(([^{};]*)\) return;$')
GOTO_TARGETS_RE = re.compile(r'goto (loc_[0-9A-Fa-f]+)')
OPAQUE_GPR_RE = re.compile(r'&ctx->gpr|ctx->gpr\[(?!\d+\])|ctx->gpr(?!\[)')


def _strip_comments(lines):
    """Yield (index, text) with comments removed; lines that are only comment are skipped."""
    in_cmt = False
    for idx, raw in enumerate(lines):
        t = raw
        out = ''
        while t:
            if in_cmt:
                k = t.find('*/')
                if k < 0:
                    t = ''
                    break
                t = t[k + 2:]
                in_cmt = False
                continue
            k = t.find('/*')
            k2 = t.find('//')
            if k2 >= 0 and (k < 0 or k2 < k):
                out += t[:k2]
                t = ''
                break
            if k < 0:
                out += t
                t = ''
                break
            out += t[:k]
            t = t[k + 2:]
            in_cmt = True
        out = out.strip()
        if out:
            yield idx, out


def opt_cr(lines, exposed):
    """lines: body lines. Returns the rewritten lines. `exposed` = names of functions whose entry reads a volatile CR
    field (direct calls to them see all fields)."""
    if not any('cr_val' in l for l in lines):
        return lines
    nodes = []          # classified lines, in order
    label_at = {}
    n_cmp = 0
    for idx, s in _strip_comments(lines):
        m = LABEL_RE.match(s)
        if m:
            nd = _Node('label', idx); nd.target = m.group(1)
            label_at[m.group(1)] = len(nodes)
            nodes.append(nd)
            s = m.group(2).strip()
            if not s:
                continue
        nd = None
        m = CMP_RE.match(s)
        if m:
            T, X, Y, sh = m.group(1), m.group(2), m.group(3), int(m.group(4))
            mx, my = OPERAND_RE.match(X), OPERAND_RE.match(Y)
            nd = _Node('cmp', idx)
            nd.f = (28 - sh) // 4
            nd.kills = 1 << nd.f
            if mx and my and sh % 4 == 0:
                nd.T, nd.A, nd.B = T, X, Y
                nd.regs = tuple(int(g) for g in (mx.group(1), my.group(1)) if g is not None)
            n_cmp += 1
            nodes.append(nd)
            continue
        m = FCMP_RE.match(s)
        if m:
            nd = _Node('cmp', idx)
            nd.f = (28 - int(m.group(1))) // 4
            nd.kills = 1 << nd.f
            nodes.append(nd)
            continue
        m = BR_RE.match(s)
        neg = False
        if m:
            neg, k, tgt = m.group(1) is not None, int(m.group(2)), m.group(3)
        else:
            m = BR_RE2.match(s)
            if m:
                k, tgt = int(m.group(1)), m.group(2)
        if m:
            nd = _Node('br', idx)
            nd.neg = neg
            nd.bit = k % 4                      # within the field: 3 LT, 2 GT, 1 EQ, 0 SO
            nd.f = (31 - k) // 4
            nd.uses = 1 << nd.f
            nd.target = tgt
            nodes.append(nd)
            continue
        writes = tuple(int(x) for x in GPR_WRITE_RE.findall(s))
        if 'ctx->cr' in s:
            if MFCR_RE.match(s):
                nd = _Node('mfcr', idx); nd.uses = ALLF
            elif 'goto' in s or 'return' in s or CALL_RE.search(s) or '{' in s and ('if' in s or 'else' in s):
                nd = _Node('complex', idx); nd.uses = ALLF
                nd.target = GOTO_TARGETS_RE.findall(s)
            else:
                nd = _Node('crother', idx)
                nd.kills, nd.uses, weird = _cr_other(s)
                nd.exit_use = 1 if weird else 0         # reused: 1 = writes ctx->cr in a way not modelled
            nd.writes = writes
            nodes.append(nd)
            continue
        if s.startswith('switch ('):
            nd = _Node('switch', idx)
            nd.uses = ALLF
            nd.target = GOTO_TARGETS_RE.findall(s)
            nodes.append(nd)
            continue
        m = GOTO_RE.match(s)
        if m:
            nd = _Node('goto', idx); nd.target = m.group(1)
            nodes.append(nd)
            continue
        if s == 'return;':
            nd = _Node('ret', idx); nd.uses = NONVOL
            nodes.append(nd)
            continue
        if PTAIL_RE.match(s):
            nd = _Node('ptail', idx); nd.uses = ALLF
            nodes.append(nd)
            continue
        m = CALL_EXACT_RE.match(s)
        if m or SYSCALL_RE.match(s):
            nd = _Node('call', idx)
            nd.uses = ALLF if (m and m.group(1) in exposed) else CR6
            nd.kills = VOLATILE
            nd.writes = writes
            nodes.append(nd)
            continue
        m = COND_GOTO_RE.match(s)
        if m and not CALL_RE.search(m.group(1)) and '*ctx' not in s and not OPAQUE_GPR_RE.search(s):
            nd = _Node('cgoto', idx); nd.target = [m.group(2)]
            nd.writes = writes
            nodes.append(nd)
            continue
        m = COND_RET_RE.match(s)
        if m and not CALL_RE.search(m.group(1)) and '*ctx' not in s and not OPAQUE_GPR_RE.search(s):
            nd = _Node('cret', idx); nd.uses = NONVOL
            nd.writes = writes
            nodes.append(nd)
            continue
        if ('goto ' in s or 'return' in s or CALL_RE.search(s) or '*ctx' in s or OPAQUE_GPR_RE.search(s)
                or 'g_trampoline_fn' in s):
            # anything else that can transfer control, call out, or write registers in a way not modelled:
            # all CR fields are live here, and no compare operand survives it
            nd = _Node('complex', idx); nd.uses = ALLF
            nd.target = GOTO_TARGETS_RE.findall(s)
            nodes.append(nd)
            continue
        if writes:
            nd = _Node('plain', idx); nd.writes = writes
            nodes.append(nd)
        continue
    if n_cmp == 0:
        return lines
    n = len(nodes)
    # successors
    for i, nd in enumerate(nodes):
        k = nd.kind
        nx = [i + 1] if i + 1 < n else []
        tg = label_at.get
        if k == 'goto':
            t = tg(nd.target); nx = [t] if t is not None else []
            if t is None:
                nd.uses = ALLF
        elif k in ('cgoto', 'complex'):
            tl = []
            for x in (nd.target or []):
                t = tg(x)
                if t is None:
                    nd.uses = ALLF      # leaves the function
                else:
                    tl.append(t)
            nx = nx + tl
        elif k == 'br':
            if nd.target:
                t = tg(nd.target)
                if t is None:
                    nd.uses |= ALLF
                nx = nx + ([t] if t is not None else [])
        elif k == 'switch':
            tl = []
            for x in nd.target:
                t = tg(x)
                if t is None:
                    nd.uses = ALLF
                else:
                    tl.append(t)
            nx = tl
        elif k in ('ret', 'ptail'):
            nx = []
        nd.succ = nx
    # forward reaching definitions per CR field. State: tuple of 8 ints (bitmask of def ids; bit 0 = anything else).
    cmp_ids = {}
    for i, nd in enumerate(nodes):
        if nd.kind == 'cmp':
            cmp_ids[i] = len(cmp_ids) + 1
    reg_mask = {}       # gpr -> mask of fusable cmp ids using it
    for i, nd in enumerate(nodes):
        if nd.kind == 'cmp' and nd.A is not None:
            for r in nd.regs:
                reg_mask[r] = reg_mask.get(r, 0) | (1 << cmp_ids[i])
    all_op_mask = 0
    for v in reg_mask.values():
        all_op_mask |= v

    def kill_ops(st, mask):
        if not mask:
            return st
        out = None
        for f in range(8):
            if st[f] & mask:
                if out is None:
                    out = list(st)
                out[f] = (st[f] & ~mask) | 1
        return tuple(out) if out is not None else st

    def transfer(i, st):
        nd = nodes[i]
        k = nd.kind
        if k == 'cmp':
            l = list(st)
            l[nd.f] = (1 << cmp_ids[i]) if nd.A is not None else 1
            return tuple(l)
        if k == 'crother':
            if nd.exit_use:
                return tuple([1] * 8)
            m = 0
            for r in nd.writes:
                m |= reg_mask.get(r, 0)
            st = kill_ops(st, m)
            if nd.kills:
                l = list(st)
                for f in range(8):
                    if (nd.kills >> f) & 1:
                        l[f] = 1
                return tuple(l)
            return st
        if k == 'mfcr':
            m = 0
            for r in nd.writes:
                m |= reg_mask.get(r, 0)
            return kill_ops(st, m)
        if k in ('call', 'complex'):
            return kill_ops(st, all_op_mask)
        if k in ('plain', 'cgoto'):
            m = 0
            for r in nd.writes:
                m |= reg_mask.get(r, 0)
            if nd.regs == ('fpr',):
                pass
            return kill_ops(st, m)
        return st
    ENTRY = tuple([1] * 8)
    state = [None] * n
    if n:
        state[0] = ENTRY
    work = [0] if n else []
    inq = set(work)
    while work:
        i = work.pop()
        inq.discard(i)
        out = transfer(i, state[i])
        for sidx in nodes[i].succ:
            if state[sidx] is None:
                state[sidx] = out
            else:
                new = tuple(a | b for a, b in zip(state[sidx], out))
                if new == state[sidx]:
                    continue
                state[sidx] = new
            if sidx not in inq:
                inq.add(sidx)
                work.append(sidx)
    # fuse: a branch whose field has exactly one reaching def, a fusable compare, and bit != SO
    fused = {}          # br node index -> cmp node index
    for i, nd in enumerate(nodes):
        if nd.kind != 'br' or state[i] is None:
            continue
        s_ = state[i][nd.f]
        if s_ & 1 or s_ == 0 or (s_ & (s_ - 1)) != 0 or nd.bit == 0:
            continue
        cid = s_.bit_length() - 1
        ci = next((j for j, c in cmp_ids.items() if c == cid), None)
        if ci is None or nodes[ci].A is None:
            continue
        fused[i] = ci
    # liveness (backward), counting only the branches that stay unfused
    use = [0] * n
    kill = [0] * n
    for i, nd in enumerate(nodes):
        u = nd.uses
        if nd.kind == 'br':
            u = 0 if i in fused else (1 << nd.f)
            if not nd.target:
                u |= NONVOL          # `if (<cr bit>) return;`
            elif nd.target not in label_at:
                u |= ALLF            # a goto out of the function sees every field
        if i == n - 1 and nd.kind not in ('ret', 'ptail', 'goto', 'switch'):
            u |= NONVOL                  # falls off the end of the function: an implicit return
        use[i] = u
        kill[i] = nd.kills if nd.kind in ('cmp', 'crother', 'call') else 0
    live_in = [0] * n
    changed = True
    while changed:
        changed = False
        for i in range(n - 1, -1, -1):
            out = 0
            for sidx in nodes[i].succ:
                out |= live_in[sidx]
            v = use[i] | (out & ~kill[i])
            if v != live_in[i]:
                live_in[i] = v
                changed = True
    live_out = [0] * n
    for i in range(n):
        o = 0
        for sidx in nodes[i].succ:
            o |= live_in[sidx]
        live_out[i] = o
    new = list(lines)
    drop = set()
    for bi, ci in fused.items():
        b, c = nodes[bi], nodes[ci]
        op = {3: '<', 2: '>', 1: '=='}[b.bit]
        cond = '((%s)(%s) %s (%s)(%s))' % (c.T, c.A, op, c.T, c.B)
        l = lines[b.line]
        m = re.search(r'\(\(ctx->cr >> \d+\) & 1\)', l)
        new[b.line] = l[:m.start()] + cond + l[m.end():]
    for ci, c in ((i, nd) for i, nd in enumerate(nodes) if nd.kind == 'cmp'):
        if c.A is not None and not (live_out[ci] >> c.f) & 1:
            drop.add(c.line)
    if not fused and not drop:
        return lines
    return [l for i, l in enumerate(new) if i not in drop]


def opt_function_lines(lines, passes, exposed):
    if 'cs' in passes:
        lines = opt_cs(lines)
    if 'cr' in passes:
        lines = opt_cr(lines, exposed)
    return lines


def opt_body(text, passes, exposed):
    """Apply the per-function passes to every function of a chunk's text."""
    out = []
    cur = None
    buf = []
    for l in text.split('\n'):
        if cur is None:
            if 'noalias' in passes and FDEF_RE.match(l):
                l = l.replace('(ppu_context* ctx) {', '(ppu_context* __restrict ctx) {')
            out.append(l)
            if FDEF_RE.match(l.replace('__restrict ', '')):
                cur = l
                buf = []
        elif l == '}':
            out.extend(opt_function_lines(buf, passes, exposed))
            out.append(l)
            cur = None
        else:
            buf.append(l)
    if cur is not None:
        out.extend(buf)
    return '\n'.join(out)


# --- the functions that read a volatile CR field before writing it ------------------------------
def find_exposed(text):
    """Names of functions that can read CR0/1/5/6/7 as left by their caller. Anything unclassifiable counts."""
    res = set()
    cur = None
    buf = []
    for l in text.split('\n'):
        if cur is None:
            m = FDEF_RE.match(l)
            if m:
                cur = m.group(1)
                buf = []
        elif l == '}':
            if any('ctx->cr' in b and 'cr_val' not in b for b in buf):
                if _entry_exposed(buf):
                    res.add(cur)
            cur = None
        else:
            buf.append(l)
    return res


def _entry_exposed(lines):
    # cheap and conservative: a CR read (branch test, mfcr, crother use) that is reachable from entry before any
    # compare writes that field in straight-line order of the text; good enough to flag the rare functions.
    written = 0
    for l in lines:
        s = l.strip()
        if CMP_RE.match(s) or FCMP_RE.match(s):
            m = re.search(r'ctx->cr & ~\(0xFu << (\d+)\)', s)
            if m:
                written |= 1 << ((28 - int(m.group(1))) // 4)
            continue
        m = BR_RE.match(s) or BR_RE2.match(s)
        if m:
            k = int(m.group(2)) if m.re is BR_RE else int(m.group(1))
            f = (31 - k) // 4
            if not (written >> f) & 1 and (VOLATILE >> f) & 1:
                return True
            continue
        if 'ctx->cr' in s:
            kills, uses, _w = _cr_other(s)
            if (uses & VOLATILE & ~written):
                return True
            written |= kills
    return False



RAW_ANCHOR = '#define vm_write64(a, v) vm_write64_mm(&_mm, a, v)\n#endif\n'
RAW_MACROS = '#define vm_raw_ld16(d, e) vm_raw_ld16_mm(&_mm, d, e)\n#define vm_raw_st16(e, s) vm_raw_st16_mm(&_mm, e, s)\n'
SO_TERM = ' | ((ctx->xer >> 31) & 1u)'


def opt_chunk(text, passes, exposed=frozenset()):
    if 'drain' in passes:
        m = DRAIN_RE.search(text)
        if m is None:
            if 'DRAIN_TRAMPOLINE' in text:
                raise SystemExit('lift_opt: DRAIN_TRAMPOLINE macro has an unexpected shape')
        else:
            toc = m.group('toc') or ''
            text = text[:m.start()] + DRAIN_NEW % toc + text[m.end():]
    if 'mem' in passes and RAW_ANCHOR in text and RAW_MACROS not in text:
        text = text.replace(RAW_ANCHOR, RAW_ANCHOR + RAW_MACROS, 1)
    if 'so' in passes and SO_TERM in text:
        text = text.replace(SO_TERM, '')
    if 'cs' in passes or 'cr' in passes or 'noalias' in passes:
        text = opt_body(text, passes, exposed)
    return text


DRAIN_RT = '''/* Out-of-line half of DRAIN_TRAMPOLINE (tools/lift_opt.py). */
#include "ppu_recomp.h"
extern "C" PPU_THREAD_LOCAL void (*g_trampoline_fn)(void*);
extern "C" void ppu_drain_slow(void* ctx)
{
    while (g_trampoline_fn) {
        void (*tf)(void*) = g_trampoline_fn;
        g_trampoline_fn = 0;
        tf(ctx);
    }
}
'''


def write_if_changed(path, data):
    if os.path.exists(path):
        with open(path, 'rb') as f:
            if f.read() == data:
                return False
    with open(path, 'wb') as f:
        f.write(data)
    return True


def is_chunk(name):
    return name.endswith(('.cpp', '.c')) and name.startswith('ppu_recomp_') and name != 'ppu_recomp_table.cpp'


def exposed_of(src):
    with open(src, 'rb') as f:
        text = f.read().decode('utf-8', errors='surrogateescape')
    return find_exposed(text)


def do_file(args):
    src, dst, passes, exposed = args
    with open(src, 'rb') as f:
        raw = f.read()
    text = raw.decode('utf-8', errors='surrogateescape')
    name = os.path.basename(src)
    if name == 'ppu_recomp.h':
        if 'mem' in passes:
            text = opt_header(text)
    elif is_chunk(name):
        text = opt_chunk(text, passes, exposed)
    return name, write_if_changed(os.path.join(dst, name), text.encode('utf-8', errors='surrogateescape'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src')
    ap.add_argument('dst')
    ap.add_argument('--passes', default=','.join(ALL_PASSES))
    ap.add_argument('-j', type=int, default=os.cpu_count() or 1)
    a = ap.parse_args()
    passes = set(p for p in a.passes.split(',') if p)
    bad = passes - set(ALL_PASSES)
    if bad:
        sys.exit('lift_opt: unknown pass %s' % ','.join(sorted(bad)))
    os.makedirs(a.dst, exist_ok=True)
    files = sorted(glob.glob(os.path.join(a.src, '*')))
    files = [f for f in files if os.path.isfile(f)]
    exposed = frozenset()
    with Pool(a.j) as p:
        if 'cr' in passes:
            ex = set()
            for r in p.imap_unordered(exposed_of, [f for f in files if is_chunk(os.path.basename(f))]):
                ex |= r
            exposed = frozenset(ex)
            print('lift_opt: %d functions read a volatile CR field first: %s'
                  % (len(exposed), ' '.join(sorted(exposed))))
        changed = sum(1 for _, c in p.imap_unordered(do_file, [(f, a.dst, passes, exposed) for f in files]) if c)
    if 'drain' in passes:
        write_if_changed(os.path.join(a.dst, 'ppu_opt_rt.cpp'), DRAIN_RT.encode())
    keep = {os.path.basename(f) for f in files} | ({'ppu_opt_rt.cpp'} if 'drain' in passes else set())
    for n in os.listdir(a.dst):
        if n not in keep and n.endswith(('.c', '.cpp', '.h')):
            os.remove(os.path.join(a.dst, n))
    print('lift_opt: %d files, %d written (%s)' % (len(files), changed, ','.join(sorted(passes))))


if __name__ == '__main__':
    main()
