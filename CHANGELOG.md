# Changelog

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
