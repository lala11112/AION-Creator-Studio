# Mascot stickers

The app's guide is Haijak, drawn as die-cut stickers in `web/public/mascot` (`NN-name-1.png`, transparent
background). `web/src/episode/Mascot.tsx` lists every pose with its width ÷ height.

- `01`–`12` are the first set (NovelAI V5).
- `13`–`34` were made on 2026-12-02 by redrawing those with NovelAI image-to-image, so the new poses keep the
  same proportions, line and colours. `00-face` is the head of `01-hello`, for small round spots.

The character's fixed features come from the Haijak brand style lock (`Brand/Character/Haijak/v1/STYLE_LOCK.md`
in the Haijak workspace): fluffy white bob with a magenta streak, one big curled ahoge, plain teal eyes, yellow
oversized hoodie, black headphones with purple rings around the neck, purple lanyard with a black tag, pale blue
wide jeans with rolled cuffs, teal-magenta-yellow-black sneakers.

## Where each pose is used

| Pose | Where |
|---|---|
| hello, tada, pointing, celebrate | home (greeting, continue, just made a series) |
| idea, mix, writing, clapper, trophy | the steps and the episode cards (topic, mood, script, shooting, finished) |
| thinking, laptop, run, waiting | while the AI or a render is working (run rides the progress bar) |
| search, folder, phone, megaphone | materials folder: searching it, the setup question, tips |
| recording, listening | voice step |
| play, popcorn | finish step (before the MP4, watching it) |
| sorry, oops, question | errors, warnings, the unsaved-changes dialog |
| fixing, artist | peeking over the settings dialogs |
| reel | the shelf of earlier episodes |

`check`, `rewind`, `thumbsup`, `sleepy`, `walk`, `heart` and the rest are spare or used on the game board.

## Making another pose

1. Pick an existing sticker with a similar stance and put it on a green canvas:
   `uv run --with pillow --with numpy --with scipy tools/mascot_sticker.py base web/public/mascot/10-thumbsup-1.png base.png`
2. NovelAI image-to-image from `base.png`: model `nai-diffusion-5-full`, 832×1216, 28 steps, scale 5, strength
   0.66–0.76 (free on Opus at this size). Raise the strength when the pose barely changes.

   Prompt (replace the last line with the pose):

   ```
   1boy, solo, chibi, super deformed, full body, simple background, green background, die-cut sticker,
   thick white outline, flat color, bold lineart, cute mascot character, boy, big head, small body,
   fluffy white hair, messy wavy short hair, hair strands, hair between eyes, one small magenta streak in bangs,
   single big thick curled ahoge, big solid aqua eyes, thick upper eyelashes, blush stickers, open mouth smile,
   bright yellow oversized hoodie, hood down, black headphones around neck with purple rings and aqua lights,
   purple lanyard, black id card with aqua symbol, pale blue baggy jeans with rolled up cuffs,
   colorful teal black yellow sneakers with pink laces,
   holding a big yellow light bulb up high with one hand, excited
   ```

   Negative prompt:

   ```
   shadow, glow, gradient background, text, watermark, signature, multiple views, 2boys, realistic, 3d,
   pattern background, border, frame, thin lines, sketch, pupils, long hair, girl, multiple ahoge,
   white id card, suspenders, belt, bag
   ```

   Add whatever the base image was holding to the negative prompt (wrench, microphone, camera, cup).
3. Cut it out: `uv run --with pillow --with numpy --with scipy tools/mascot_sticker.py cut render.png web/public/mascot/35-name-1.png`
4. Add the pose to `POSES` in `web/src/episode/Mascot.tsx` with the width ÷ height the cut command printed.

Throw a render away when the streak, ahoge or outfit drifts (two ahoge, a bag strap, text in the picture); another
seed is quicker than repairing it.
