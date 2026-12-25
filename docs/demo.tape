# The README animation: `corral --demo`, rendered by .github/workflows/demo-gif.yml.
# Run locally with `vhs docs/demo.tape` (needs vhs, ttyd, ffmpeg, tmux, fzf).

Output docs/demo.gif

Set Shell bash
Set FontSize 15
Set Width 1300
Set Height 640
Set Padding 16
Set Theme "Catppuccin Mocha"
Set TypingSpeed 40ms

Hide
Type "export PATH=$PWD/.venv/bin:$PATH && clear && corral --demo"
Enter
Sleep 7s
Show

# Everyone in the corral: working, asking permission, finished, idle; today's spend on top
Sleep 2.5s
Screenshot docs/frames/1-overview.png

# Tab jumps to the next session that needs you; Space opens it on the stage
Tab
Sleep 700ms
Space
Sleep 1.5s
Screenshot docs/frames/2-permission.png

# Allow it: it carries on working
Type "y"
Enter
Sleep 2s
Screenshot docs/frames/3-allowed.png

# Back to the sidebar (tmux: prefix, then ←), close a finished session, and bring it back with u
Ctrl+B
Left
Sleep 600ms
Down
Sleep 400ms
Type "x"
Sleep 900ms
Type "y"
Sleep 1.2s
Screenshot docs/frames/4-closed.png
Type "u"
Sleep 1.5s
Screenshot docs/frames/5-recover.png
Enter
Sleep 2.5s
Screenshot docs/frames/6-back.png
