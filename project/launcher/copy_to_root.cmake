# cmake -DSRC=<built launcher> -DDST=<folder with PLAY.bat> -P copy_to_root.cmake
# The classic (Win32) launcher is always copied as DemonsSoulsLauncher-classic.exe. It is copied as
# DemonsSoulsLauncher.exe too only when that is missing or is itself a classic build: the Tauri launcher (from a
# release ZIP, or setup/update.py's launcher step in a git clone) has "WebView2" in it and is never overwritten by
# the game build. So a kit that never got the Tauri exe (a git clone offline) still has a DemonsSoulsLauncher.exe.
# An open launcher locks its exe: then this says so and the build goes on (the next one copies it).
file(COPY_FILE "${SRC}" "${DST}/DemonsSoulsLauncher-classic.exe" RESULT r ONLY_IF_DIFFERENT)
if(r)
    message(WARNING "DemonsSoulsLauncher-classic.exe was not copied next to PLAY.bat (${r}); close the launcher and build again.")
endif()
set(main "${DST}/DemonsSoulsLauncher.exe")
set(main_is_classic TRUE)
if(EXISTS "${main}")
    file(STRINGS "${main}" tauri REGEX "[Ww][Ee][Bb][Vv][Ii][Ee][Ww]2" LIMIT_COUNT 1)
    if(tauri)
        set(main_is_classic FALSE)
    endif()
endif()
if(main_is_classic)
    file(COPY_FILE "${SRC}" "${main}" RESULT r ONLY_IF_DIFFERENT)
    if(r)
        message(WARNING "DemonsSoulsLauncher.exe was not copied next to PLAY.bat (${r}); close the launcher and build again.")
    endif()
endif()
