# Nib terminal demo (VHS tape). Every command runs live; the only hidden step is the shell setup.
Output "/workspace/nib-demo/nib-demo.mp4"
Output "/workspace/nib-demo/nib-demo.gif"

Set Shell "bash"
Set FontSize 20
Set Width 1280
Set Height 760
Set Padding 28
Set Theme "Catppuccin Mocha"
Set TypingSpeed 35ms
Set CursorBlink false
Set WindowBar Colorful
Set WindowBarSize 36

Hide
Type "export NIB_HOME=/workspace/nib-demo/home PS1='$ ' && rm -rf $NIB_HOME && clear" Enter
Sleep 500ms
Show

Type "nib" Sleep 300ms Enter
Sleep 1.5s
Type "I want to learn how to bake sourdough bread this winter." Sleep 200ms Enter
Sleep 3s
Type "It seems like the starter is the hardest part, because it is alive and needs feeding every day." Sleep 200ms Enter
Sleep 3s
Type "/mode feynman" Sleep 200ms Enter
Sleep 2.5s
Type "The starter is flour and water that catches wild yeast, and the bubbles mean the yeast is eating and making gas." Sleep 200ms Enter
Sleep 3.5s
Type "/window 300" Sleep 200ms Enter
Sleep 2.5s
Type "My kitchen is cold in the mornings, so the dough rises slowly and I have to be patient." Sleep 200ms Enter
Sleep 3.5s
Type "/save" Sleep 200ms Enter
Sleep 2.5s
Type "/quit" Sleep 200ms Enter
Sleep 2s
Type "nib list" Sleep 200ms Enter
Sleep 3s
Type "nib open $(ls $NIB_HOME/sessions | sed 's/.json//')" Sleep 200ms Enter
Sleep 3s
Type "This morning the loaf finally had a crackly crust, and the kitchen smelled wonderful." Sleep 200ms Enter
Sleep 3.5s
Type "/quit" Sleep 200ms Enter
Sleep 3s
