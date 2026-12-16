# Nib demo

Nib is a journal that asks back. You write a line, and Nib answers with one short question or reflection
that helps you go a little further. It runs entirely on your own computer, with no account, no internet
and no AI calls.

Everything below comes from real Nib sessions recorded on December 16, 2026. Nothing was staged or edited
into the output. The sample topic is light on purpose: learning to bake sourdough bread.

## Terminal demo (about 58 seconds)

![Nib terminal demo](demo/nib-demo.gif)

Also available as a video: [demo/nib-demo.mp4](demo/nib-demo.mp4). Copies of both are also at
`/workspace/nib-demo/nib-demo.gif` and `/workspace/nib-demo/nib-demo.mp4`.

What happens in the recording:

1. **It asks back.** Start with `nib` and write *"I want to learn how to bake sourdough bread this winter."*
   Nib answers: *"You want to learn how to bake sourdough bread this winter." Tell me more about that.*
   The next line, about the starter, gets *How sure are you, really, on a scale you'd trust?*
2. **A mode switch.** `/mode feynman` changes how Nib listens: it now asks you to explain things simply,
   as if teaching someone. After the explanation of the starter, Nib asks
   *How would you know if you'd explained starter correctly?*
3. **The context window.** `/window 300` makes Nib look only at the last 300 words when it follows ideas
   and brings back dropped threads. Nib confirms: *Nib now looks at 300 words. Your journal still keeps every word.*
4. **Save.** `/save` writes the journal and keeps the session going. `/quit` saves and leaves.
5. **Resume.** `nib list` shows the saved session. `nib open <session id>` reopens it:
   *Welcome back. Pick up wherever you like.* Writing continues in the same journal, still in Feynman mode.

The recording was made with [VHS](https://github.com/charmbracelet/vhs) from [demo/demo.tape](demo/demo.tape).
The only hidden step is the shell setup (a fresh data folder for the demo). Every command you see runs live.

## The standalone browser page

Open `ts/standalone/nib.html` in any browser. There is nothing to install, and the page makes no network
requests. These screenshots are from one real session in headless Chrome, on the same sourdough topic.

| | |
|---|---|
| ![Welcome](demo/01-welcome.png) | ![Nib asks back](demo/02-asks-back.png) |
| 1. The page opens, ready to write. | 2. **It asks back** after each line. |
| ![Feynman mode](demo/03-feynman-mode.png) | ![Context window setting](demo/04-context-window-setting.png) |
| 3. **A mode switch** to Feynman with the menu at the top. | 4. **The context window setting**: "How far back Nib looks", set to the last 300 words. |
| ![Saved](demo/05-saved.png) | ![Reflection Map](demo/06-reflection-map.png) |
| 5. **Save** keeps the entry in this browser and downloads the session file. | 6. The Reflection Map shows what you kept coming back to. |
| ![Resume offer](demo/07-resume-offer.png) | ![Resumed](demo/08-resumed.png) |
| 7. After reloading the page, Nib offers to continue the unfinished entry. | 8. **Resume**: the whole entry comes back, and writing carries on. |

## Try it yourself

```bash
pip install -e .        # in a virtual environment
nib                     # terminal journal
```

Or open `ts/standalone/nib.html` in your browser. Type `/help` in the terminal for all commands.
