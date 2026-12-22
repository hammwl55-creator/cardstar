# Changelog

## 0.3.0

Settings files from 0.1.x and 0.2.x keep working with no edits; they get the
new default look (neon). Logging in, codecs and keys are unchanged.

- **New look.** Two themes: **neon** (default: deep dark background, violet
  lines, magenta TX, cyan RX) and **minimal** (terminal background, grey lines,
  one soft accent). A thin frame with the node, your link's codec and a link
  dot in the top line; a coloured TX / RX label; slim level meters for your mic
  and for received audio; short key help in the bottom line. Pick it in setup
  (new Theme field, the last one) or with `"theme"` in the settings file. Plain
  ASCII on terminals that are not UTF-8.
- **Fills the Cardputer's screen.** Under Gh0st OS the layout follows
  gh0st-term's text size (Fn+r / Fn+t): 53x12, 40x10, 40x9 or 32x8, instead of
  a fixed 46x10. CardStar only reads the size. `"screen": "40x9"` in the
  settings file (or `CARDSTAR_SCREEN`) sets it by hand. A one-column margin
  keeps the frame clear of the screen edge.
- **Screen off.** Gh0st OS pauses apps when the screen turns off, which ended
  calls. CardStar now asks to run in the background (launcher entry and Store
  listing); if it still gets paused, it says so: turn on "Runs in background"
  for CardStar in Settings.
- **Headphones.** Received audio is sent as two identical channels, so both
  ears get it whatever the system's mono handling. Mic input unchanged.
- Tests: `tests/test_v030.py` (old settings files, theme and screen settings,
  text sizes, stereo); every screen is checked at each size in both themes.

## 0.2.1

- **Fix: no sound from some hubs.** When a hub starts sending the moment
  it answers (an Ampersand hub playing a cached greeting does this), its first
  packet can be stamped a few milliseconds off the regular 20 ms steps that
  follow. CardStar timed playback from that first packet and then threw away
  every later packet as "late", so the whole call stayed silent: greeting,
  parrot and everyone talking. It now follows the hub's steps instead.
  Packets that really are late are still dropped as before. Affects ulaw and
  slin16, and 0.1.x/0.2.0 alike; no settings change.
- Tests: `tests/test_jitter.py` (the playback buffer, including real timing
  captured from such a hub, timing only), and calls to a fake hub that starts
  off-grid in `tests/test_v020.py`.

## 0.2.0

Settings files from 0.1.x keep working with no edits. Without the new
settings, CardStar logs in and sounds exactly as before: IAX2 username and
secret (MD5 only, plain text still refused), ulaw.

New, both off by default:

- **Private node login.** For Ampersand hubs that let a node in by its number
  and the address it calls from ("private put"), with no secret. Setup:
  Login = private, then your node number in "My node". If the hub asks for a
  password anyway, CardStar says "Hub wants a password: private node set?"
- **slin16 (16 kHz audio).** Setup: Audio = slin16. CardStar then offers
  slin16 first and ulaw as the fallback, so servers without slin16 still work.
  Ampersand and Asterisk put slin16 on the wire in opposite byte orders;
  CardStar works out which from the first sound it hears (muted until it
  knows, so you never get a burst of noise) and sends the same way. Can be
  fixed with `"slin_byte_order": "little"` or `"big"` in the settings file.
  The Cardputer's own speaker adds little; headphones show the difference.

Also:

- The main screen shows the codec of your own link: "Your link: ULAW" or
  "Your link: SLIN16". Only the link between CardStar and the node: other
  links on the node may use a narrower codec.
- The setup screen scrolls when there are more fields than rows. Login and
  Audio are picked with Left/Right.
- Tests: `tests/test_v020.py` calls small local IAX2 servers to prove old
  settings files dial exactly as before, plus the new login and slin16.

## 0.1.7

- Compact 46x10 layout for Gh0st OS's terminal.
