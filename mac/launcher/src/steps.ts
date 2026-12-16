/** The Updates page's numbered cards count only the ones this system shows. */
export function numberSteps(root: ParentNode) {
  root.querySelectorAll(".card.step:not(.hidden) .step-no").forEach((n, i) => (n.textContent = String(i + 1)));
}
