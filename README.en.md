# DartDeck

[Deutsch](README.md)

Turns a computer running Fedora Workstation into a darts computer: DartDeck sets up Android (Waydroid), DartBridge and,
if you like, Autodarts, and starts everything from one interface.

## Install

You need Fedora Workstation 45 or newer, an Intel or AMD processor (64-bit) and 12 GB of free disk space. In a terminal:

```
curl -fsSL https://raw.githubusercontent.com/hardy73/dartdeck/main/install.sh | bash
```

DartDeck then opens and an assistant guides you through the rest.

## Play

Under “Play”, a tap on a tile starts the app. With “Arrange” you move the tiles on a grid to where you want them; full
screen and window remember their arrangement separately. DartBridge is built into DartDeck.
There is more under “Guide” in the sidebar.

Autodarts has its own page: play, set up the board, update and, if you like, add browser extensions (Autodarts Layouts,
Tools for Autodarts). These come from the Chrome Web Store and from other developers. DartDeck adds them as a
policy for Chromium, which is why the browser says “Managed by your organization”.

Under “Dartboard” you design your own board with colors, texts, fonts and logos, or use the design from DartBridge. It hangs
in the background and, if you like, on the desktop and on the drawn board in Autodarts.
DartDeck can also sync your designs and logos with DartBridge in both directions.

## Touchscreen

DartDeck can be operated entirely by finger. “Settings → Screen and touch” offers an on-screen keyboard, sliders with a
preview for the size of the picture, text, bar and window buttons, and picture rotation, for example for a screen mounted
in portrait.

## Language

DartDeck speaks English and German. “Settings → Language” changes everything at once: DartDeck, Fedora, DartBridge,
Android and the keyboard. Fedora shows the new language after the computer has been restarted.

Another language only needs another file in [app/dartdeck/sprachen](app/dartdeck/sprachen), most easily a translated copy
of `en.json`. `werkzeug/sprachen.py` reports missing texts. For DartDeck to operate the Play Store in that language, its
buttons also belong in `LABELS` and `BLOCKED` in `wd_helper.py`.

## Updates

DartDeck updates itself when nobody is playing or when you quit. You can turn this off under “Settings → Updates and help”. Only
versions with a valid signature are installed. You can also return to the previous version there.

## License

MIT, see [LICENSE](LICENSE). Third-party software: [THIRD_PARTY.txt](app/THIRD_PARTY.txt).
DartBridge, Waydroid, Autodarts and the darts apps have their own licenses and are only downloaded by DartDeck.
