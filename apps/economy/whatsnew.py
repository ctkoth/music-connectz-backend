"""Tell members when there is something new to use (Corey: "notify users of new features like BookZ when made").

`FEATURES` is the list, oldest first, and it is the whole of what a new app or a big feature needs: **add a row in the same
change that ships it.** The hourly cron (`announce_features`) does the rest.

- **Once each, for everybody.** `FeatureNotice` is the lock (its key is unique and the row is made before anybody is told), so
  two runs at once cannot announce a feature twice. The cost, as with every notice here: a run that dies halfway is not repeated.
- **At most one a day** (`GAP_HOURS`), in list order. Several things often ship together, and a phone that buzzes four times for
  them is one that gets muted.
- **Not before `live`**, so nobody is sent to a screen that is still deploying.
- **Only what a member would open.** Fixes and small changes do not belong here: the test for a row is whether somebody who
  was told would thank you for it.
- **Not before it is true.** A row may carry `when`, a check that has to answer yes first (Corey's voice in BookZ: not until
  there is a book read in it). One that is waiting holds nobody else up.
- **Not to somebody in their first day**, who is being shown everything as it is.
- In the bell for everyone, and pushed to phones that allow it; its own switch in notification settings turns it off.
- **In the voice the member picked** (VoiceZ, App guides): `lines` holds one per platform voice, written by hand (`line_for`).
  Each is a claim about the code, says the same facts as `standard`, and names the limit when there is one.
- It pays and costs nothing.
"""
from datetime import datetime, timedelta, timezone as tz

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

KIND = "whatsnew"
GAP_HOURS = 20
SETTLE_HOURS = 24


def _at(y, m, d, h=0):
    return datetime(y, m, d, h, tzinfo=tz.utc)


def _read_by_corey():
    from .models import BookNarration
    return BookNarration.objects.exclude(file="").exists()


# key (never reuse one), the tab its button opens, when the screen is up, and what is said in each voice.
FEATURES = [
    {"key": "bookz", "tab": "bookz", "live": _at(2026, 12, 24), "lines": {
        "standard": "📖 New: BookZ. Any book in 5, 10 or 15 minutes, read out loud to you. Your plan sets how long.",
        "corey": "📖 BookZ is live. I always had more books than hours, so pick a book, take 5, 10 or 15 minutes, and it "
                 "reads you the heart of it. Your plan sets how long. 🎧",
        "lilith": "BookZ is new. If a pile of unread books has been weighing on you, pick one and it reads you the main "
                  "ideas in 5, 10 or 15 minutes. Your plan sets how long. 🌙",
        "leemy": "📖 New app: BookZ. Pick a book, pick a length, press Listen. 5, 10 or 15 minutes. Your plan sets which. Tails up! 🐒",
        "polly": "📖 There's a new place called BookZ. It reads you the short version of a book, in 5, 10 or 15 minutes. "
                 "Your plan sets how long. Maybe one will feel like a friend. ❄️"}},
    {"key": "sentencez_import", "tab": "sentencez", "live": _at(2026, 12, 25, 2), "lines": {
        "standard": "📝 New in SentenceZ: bring in your Word, Markdown and text files. Each one becomes a note. Free.",
        "corey": "📝 All those lyrics sitting in old Word files? Bring them home. SentenceZ opens Word, Markdown and text "
                 "now, and each file becomes its own note. Free. 🔥",
        "lilith": "The words you left in old files can come with you now. SentenceZ opens Word, Markdown and text, and each "
                  "one becomes a note. It's free. 🌙",
        "leemy": "📝 SentenceZ: file import. Word, Markdown, text. One file, one note. Originals untouched. Free. 🐒",
        "polly": "📝 SentenceZ can open your Word, Markdown and text files now, and each one turns into its own note. It's "
                 "free. Maybe there's an old song in there that missed you. ❄️"}},
    {"key": "journalz_pictures", "tab": "journalz", "live": _at(2026, 12, 25, 2), "lines": {
        "standard": "📔 New in JournalZ: add several pictures to one entry, and see every picture you've kept on one page. Free.",
        "corey": "📔 One picture never told the whole day. JournalZ takes several on one entry now, and every one you've "
                 "kept sits on one page, so you can watch your own story build. Free.",
        "lilith": "Some days need more than one picture. JournalZ lets you add several to an entry now, and look back at all "
                  "of them on one page. Private unless you choose otherwise, and free. 🌙",
        "leemy": "📔 JournalZ: several pictures per entry. All of them on one page, sorted by month. Free. Good order. 🐒",
        "polly": "📔 You can put lots of pictures on one JournalZ entry now, and there's a page with all of them together, "
                 "like a little snow globe of your days. It's free. ❄️"}},
    {"key": "videoz_greenscreen", "tab": "videoz", "live": _at(2026, 12, 24), "lines": {
        "standard": "🎬 New in VideoZ: green screen. Take the background out of your video and put anything behind you. Free.",
        "corey": "🎬 Green screen just landed in VideoZ. Pull the background out, put yourself anywhere, and nobody has to "
                 "know it was your kitchen. Free. 🔥",
        "lilith": "You don't need the perfect room to make the video you see in your head. VideoZ has green screen now, so "
                  "you can put anything behind you. It's free. 🌙",
        "leemy": "🎬 VideoZ: green screen. Pick the colour, background gone, put your own behind. Free. 🐒",
        "polly": "🎬 VideoZ has green screen now, so you could be anywhere. What if you sang under the northern lights? "
                 "It's free. ❄️"}},
    {"key": "videoz_captions", "tab": "videoz", "live": _at(2026, 12, 26), "lines": {
        "standard": "💬 New in VideoZ: captions. Paste your lyrics, tap along to time them, or open an SRT or VTT file. Free.",
        "corey": "💬 Lyric videos, right in VideoZ. Paste your words, play the song, tap as each line lands. Got an SRT or VTT "
                 "file already? It opens those too. Free. 🔥",
        "lilith": "Some people will hear your song with the sound off first. VideoZ can put your words on screen now: paste them "
                  "and tap along, or open an SRT or VTT file. It's free. 🌙",
        "leemy": "💬 VideoZ: captions. Paste lyrics, press play, tap each line. SRT and VTT files open too. Free. 🐒",
        "polly": "💬 You can put your words on your video in VideoZ now. Paste them and tap along with the song, or open an SRT "
                 "or VTT file. It's free. Maybe someone will sing with you. ❄️"}},
    {"key": "cleanconnectz_space", "tab": "cleanconnectz", "live": _at(2026, 12, 27), "lines": {
        "standard": "🧹 New in Clean ConnectZ: see what is taking your space, find duplicate files, and your music sessions are kept "
                    "whole. On a computer, in Chrome or Edge.",
        "corey": "🧹 Your drive is full and you don't know why. Clean ConnectZ shows you now, finds the duplicates, and keeps your "
                 "music sessions whole so no beat loses its sounds. On a computer, in Chrome or Edge.",
        "lilith": "A full drive can feel like a lot. Clean ConnectZ shows what is taking the space now, finds duplicate files, and "
                  "keeps your music sessions whole. On a computer, in Chrome or Edge. 🌙",
        "leemy": "🧹 Clean ConnectZ: space by kind and folder. Duplicates found. Music sessions kept whole. On a computer, in "
                 "Chrome or Edge. Tidy! 🐒",
        "polly": "🧹 Clean ConnectZ can show you what's filling your computer now, and find files you have twice. It keeps your "
                 "music sessions whole, so nothing you made gets lost. It works in Chrome or Edge. ❄️"}},
    {"key": "singz_singalong", "tab": "singz", "live": _at(2026, 12, 28), "lines": {
        "standard": "🎶 New in SingZ: Sing along. Follow a melody and see your pitch drawn on it, note by note. Use a built-in tune "
                    "or your own. Free.",
        "corey": "🎶 You can feel when you're off, but now you can see it. Sing along in SingZ draws your pitch right on the melody, "
                 "shows you the hard part, and lets you run it again. Bring your own tune or use ours. Free. 🔥",
        "lilith": "Pitch can feel like something you either have or you don't. Sing along in SingZ lets you see it, note by note, on "
                  "a built-in tune or one of your own, and nobody else hears it. It's free. 🌙",
        "leemy": "🎶 SingZ: Sing along. The melody scrolls, you sing, your pitch is drawn on it. Built-in tunes or your own file. Free. 🐒",
        "polly": "🎶 There's a sing along in SingZ now. The notes float past and you can see your voice drawing a little line on "
                 "them. You can use one of our tunes or your own. It's free. ❄️"}},
    {"key": "rapz_ridethebeat", "tab": "rapz", "live": _at(2026, 12, 29), "lines": {
        "standard": "🥁 New in RapZ: Ride the beat. Rap over a beat, ours or yours, and see where every syllable landed. It finds your "
                    "pocket and shows you the loose bars. Free.",
        "corey": "🥁 Every rapper sits somewhere on the beat, and now you can see where. Ride the beat in RapZ finds your pocket, shows "
                 "you the bar that slipped, and loops it till it's tight. Your beat or ours. Free. 🔥",
        "lilith": "Your flow has its own place on the beat, and it doesn't have to be anybody else's. Ride the beat in RapZ shows you "
                  "where yours sits, bar by bar. It's free, and nobody hears it but you. 🌙",
        "leemy": "🥁 RapZ: Ride the beat. Pick a beat, put headphones on, rap. Every syllable is a dot on the bar, so you can see which "
                 "bars are loose. Free. 🐒",
        "polly": "🥁 You can rap over a beat in RapZ now, and it shows little dots for where your words landed. If you don't have words "
                 "yet, it can give you some to play with. It's free. ❄️"}},
    {"key": "songz_songmap", "tab": "songz", "live": _at(2026, 12, 30), "lines": {
        "standard": "🗺️ New in SongZ: Song map. Open a finished song to see which part comes back and when, cut the clip to post, and "
                    "hear the song opened another way. Free.",
        "corey": "🗺️ Your song has a part people wait for. Song map in SongZ shows you where it is and how long you make them wait, "
                 "then cuts the clip for you. See it before they do. Free. 🔥",
        "lilith": "It's hard to hear your own song the way a stranger does. Song map in SongZ shows you its shape: what returns, when, "
                  "and what they'd hear first. It's free, and it stays on your device. 🌙",
        "leemy": "🗺️ SongZ: Song map. Open a song. It marks every part on a line, stars the one that comes back, and cuts a clip on "
                 "the bar so it loops clean. Free. 🐒",
        "polly": "🗺️ SongZ can draw a little map of your song now. You can see the part that keeps coming back, and make a clip of it to "
                 "share. It's free. ❄️"}},
    {"key": "daw_modulators", "tab": "trumptoupee", "live": _at(2026, 12, 31), "lines": {
        "standard": "🎛️ New in every DAW: effects that move by themselves, chains inside chains, and clips that keep their notes. "
                    "Trump Toupee also launches your own clips. Free.",
        "corey": "🎛️ Your mix should be moving while you sleep. Every DAW here can now make an effect follow the beat, the voice, or a "
                 "line you draw, and Trump Toupee launches your own clips live. Free. 🔥",
        "lilith": "Some songs feel flat because nothing in them breathes. In every DAW an effect can now rise and fall with your voice, "
                  "and a clip keeps its notes if you change your mind. It's free. 🌙",
        "leemy": "🎛️ All DAWs: open an effect, press + LFO, pick a setting. It moves on the beat, live and in the bounce. Clips made "
                 "from notes stay notes. Trump Toupee launches your own clips. Free. 🐒",
        "polly": "🎛️ The effects can wiggle all by themselves now! Maybe draw some little steps and see what happens? And Trump Toupee "
                 "can play your own clips when you press a pad. It's free. 🐻‍❄️",
    }},
    {"key": "videoz_kept", "tab": "videoz", "live": _at(2027, 1, 1), "lines": {
        "standard": "🎬 VideoZ keeps your videos on your device now, so closing the tab loses nothing. New too: a visualizer that moves "
                    "with your sound, voice-over, and crop. Free.",
        "corey": "🎬 No more losing an edit because the tab closed. VideoZ holds onto your work now, and it can make a visualizer that "
                 "moves with your track, so a song never needs to wait on a video. Free. 🔥",
        "lilith": "Losing something you were making hurts more than people admit. VideoZ keeps your videos now, even if the tab closes. "
                  "It can also turn a song into something that moves. It's free. 🌙",
        "leemy": "🎬 VideoZ: your videos stay on this device after you close the tab. Press Visualizer and the bars follow the sound. "
                 "Press Record and talk over it. Crop is in the panel. Free. 🐒",
        "polly": "🎬 VideoZ remembers what you were making now, even if you close it! And it can draw wiggly bars that dance to your "
                 "song. Maybe try the ring one? It's free. 🐻‍❄️",
    }},
    {"key": "breathz_test", "tab": "breathz", "live": _at(2027, 1, 2), "lines": {
        "standard": "🫁 New in BreathZ: follow a pattern with your eyes closed, make patterns of your own, and time how long one breath "
                    "lasts. Free.",
        "corey": "🫁 The bar you keep running out of air on isn't talent, it's lungs. BreathZ times your longest breath now, so you can watch "
                 "it grow. Free. 🔥",
        "lilith": "Sometimes the kindest thing is to close your eyes and be led. BreathZ has a soft sound to breathe with now, and it can "
                  "tell you how long your breath really lasts. It's free. 🌙",
        "leemy": "🫁 BreathZ: press Start and hold a note. It times it and says how steady it was. There's a sound to follow, and you can "
                 "build your own pattern. Free. 🐒",
        "polly": "🫁 BreathZ hums along with you now, so you can shut your eyes! And maybe see how long you can hold one note? I like making "
                 "my own patterns. It's free. 🐻‍❄️",
    }},
    {"key": "beatz_store", "tab": "beatz", "live": _at(2027, 1, 3), "lines": {
        "standard": "🥁 BeatZ is a real beat store now. Hear any beat, then license the clean files, with the limits in writing. Producers: "
                    "your tag goes over the preview for you. Listening and listing are free.",
        "corey": "🥁 Producers, stop giving the whole beat away to prove it's good. BeatZ tags the preview and gives the clean files only to "
                 "whoever licensed them. Your prices, your limits. Listening and listing are free. 🔥",
        "lilith": "If sharing a beat has ever felt like losing it, BeatZ keeps it yours. People hear it with your tag on, and you decide what "
                  "they may do with it. Listening and listing are free. 🌙",
        "leemy": "🥁 BeatZ: press play, open the licenses, read the limits, pick one. Producers: drop in a WAV. It finds the BPM and key and "
                 "makes the tagged preview. Listening and listing are free. 🐒",
        "polly": "🥁 There's a proper shop for beats now! You can hear them all, and maybe rap over one before you choose. Every one says what "
                 "you're allowed to do. Listening and listing are free. ❄️",
    }},
    {"key": "daw_recent", "tab": "dawz", "live": _at(2027, 1, 4), "lines": {
        "standard": "🎛️ New in every DAW: your recent sessions are on top, the same on every device. And the new Android app records from a "
                    "mixer you plug in, or your Bluetooth headset. Free.",
        "corey": "🎛️ Start it on the computer, finish it on the phone. Your recent sessions sit on top of every DAW now, and the new Android app "
                 "records from your Bluetooth headset or a mixer you plug in. Free. 🔥",
        "lilith": "You don't have to hunt for the song you left half done. Your recent sessions wait at the top of every DAW, on every device, and "
                  "the new Android app can record from your headset or a mixer. It's free. 🌙",
        "leemy": "🎛️ DAWs: recent sessions, top of the page, same order on every device. New Android app: records from a Bluetooth headset or a plugged-in mixer. Free. 🐒",
        "polly": "🎛️ Your songs remember where you left them now, on top of every DAW and on every device. And the new Android app can listen to "
                 "your headset or a mixer. It's free. ❄️"}},
    {"key": "recording_desk", "tab": "dawz", "live": _at(2027, 1, 5), "lines": {
        "standard": "🎬 New: the recording desk. Tuner, metronome, chords and your SentenceZ lyrics in one panel, with Record always in it. In every DAW "
                    "and every coach. Free.",
        "corey": "🎬 Tune up, set the tempo, find the chords, read your lyrics, hit Record. One panel, nothing to juggle. The recording desk is in every DAW "
                 "and every coach. Free. 🔥",
        "lilith": "You don't have to hold the words in your head and the phone in your hand. The recording desk keeps your lyrics, tuner, click and chords "
                  "together while you record. It's free. 🌙",
        "leemy": "🎬 Recording desk: tuner, metronome, chords, lyrics, Record. One panel, in that order. Every DAW, every coach. Free. 🐒",
        "polly": "🎬 Your words can stay on the screen while you sing them now, with the tuner and the chords beside them. It's called the recording desk, and "
                 "it's free. ❄️"}},
    {"key": "daw_sit", "tab": "dawz", "live": _at(2027, 1, 6), "lines": {
        "standard": "🎤 New for StatZ, and in the free sample: Sit the vocals. One press sets every track around your voice, clears what covers the "
                    "words and leaves room for mastering.",
        "corey": "🎤 One press and the vocal sits. Every fader set around your voice, the mud out of the way, room left for the master. StatZ has it, "
                 "and the free sample lets you hear it. 🔥",
        "lilith": "Your voice shouldn't have to fight the beat. With one press, Sit the vocals makes space for it on every track. It's in StatZ and "
                  "the free sample. 🌙",
        "leemy": "🎤 Sit the vocals: one press, every fader set, each move explained, one Undo. In every DAW. StatZ, or the free sample. 🐒",
        "polly": "🎤 If the music is hiding your voice, one press can make room for it now. It's called Sit the vocals. It's in StatZ, and the free "
                 "sample too. ❄️"}},
    {"key": "boardz_votes", "tab": "boardz", "live": _at(2027, 1, 7), "lines": {
        "standard": "🪧 BoardZ is a real message board now: votes, polls, files, search and answers to a reply. Anything you make here can go on a "
                    "thread. Free.",
        "corey": "🪧 BoardZ grew up. Votes, polls, files, search, and you can drop anything you made in any app right on a thread and see who's "
                 "feeling it. Free. 🔥",
        "lilith": "If you've been working something out alone, BoardZ is a gentler place to ask now. Add a file, a poll or something you made, and "
                  "save the answers that help. It's free. 🌙",
        "leemy": "🪧 BoardZ, updated: votes, polls, files, search, answers to a reply, follow and save. Send work to a thread from any app. "
                 "Free. 🐒",
        "polly": "🪧 Maybe you made something and want to show it? You can put it on a board now, and people can say what helped. It's "
                 "free. ❄️"}},
    {"key": "collab_space", "tab": "collabz", "live": _at(2027, 1, 8), "lines": {
        "standard": "🤝 New in CollabZ: your Premium or StatZ plan covers everybody you work with. Share one song or file, take turns, and they can "
                    "send work as big as your plan takes.",
        "corey": "🤝 Your plan works for your whole team now. If you're on Premium or StatZ, anybody you hire can send you full-size sessions, and "
                 "you pass the same song back and forth. 🔥",
        "lilith": "If you've paid for Premium or StatZ, it can look after the people you make things with too. Share one session in CollabZ and "
                  "take turns, so nobody's work gets lost. 🌙",
        "leemy": "🤝 CollabZ, updated: one Premium or StatZ plan covers the whole collab. One shared copy, one person's turn at a time, earlier "
                 "versions kept. 🐒",
        "polly": "🤝 Maybe you have Premium or StatZ and your friend doesn't? Your plan can cover you both now, and you can make a song together, "
                 "one turn each. ❄️"}},
    {"key": "messagez_groups", "tab": "messagez", "live": _at(2027, 1, 9), "lines": {
        "standard": "💬 New in MessageZ: group chats, voice messages, and files on any message. Search what was said, and take back "
                    "something you sent. Free.",
        "corey": "💬 Get the whole crew in one chat now. Voice notes, beats, pictures, whatever you're working on goes right in the "
                 "message. Said the wrong thing? Take it back. Free. 🔥",
        "lilith": "The people you make things with can be in one place now. MessageZ has group chats and voice messages, and you're "
                  "always asked before you're in one. It's free. 🌙",
        "leemy": "💬 MessageZ, updated: group chats, voice messages, files, search, delete. You join a group only if you say yes. Free. 🐒",
        "polly": "💬 Sometimes a voice is easier than typing. You can send one in MessageZ now, and maybe start a little group with your "
                 "friends. It's free. ❄️"}},
    {"key": "postz_schedule", "tab": "postz", "live": _at(2027, 1, 10), "lines": {
        "standard": "📣 New in PostZ: pick a time and your post goes out by itself, ask a poll, keep posts for later, search, and see just "
                    "the people you follow. Free.",
        "corey": "📣 Write it now, drop it when your people are awake. PostZ posts it for you. Run a poll, let them pick the hook, and see "
                 "only who you follow. Free. 🔥",
        "lilith": "You can write a post while you feel it, and let it go out when the time is right. PostZ keeps it for you. There are polls "
                  "too, if you'd like to ask. It's free. 🌙",
        "leemy": "📣 PostZ, updated: scheduled posts, drafts, polls, saved posts, search, a following feed, answers under comments. Free. 🐒",
        "polly": "📣 Maybe you're not ready to post it yet? PostZ can hold it and send it later. You can ask a little question too, and people "
                 "pick an answer. It's free. ❄️"}},
    {"key": "playlistz_play", "tab": "playlistz", "live": _at(2027, 1, 11), "lines": {
        "standard": "🎧 New in PlaylistZ: press play and the whole list plays, with next, shuffle and repeat. Mix songs from here with YouTube "
                    "and SoundCloud, and keep other people's lists. Free.",
        "corey": "🎧 Press play and let it ride. Your playlist runs start to finish now, songs from here next to YouTube and SoundCloud, and "
                 "the link plays for anybody you send it to. Free. 🔥",
        "lilith": "Sometimes a feeling needs more than one song. PlaylistZ plays your whole list now, one after another, and you can keep the "
                  "ones other people made. It's free. 🌙",
        "leemy": "🎧 PlaylistZ, updated: play all, next, shuffle, repeat. Search for tracks. Paste many links together. Keep or copy a list. "
                 "Free. 🐒",
        "polly": "🎧 Your playlists can play by themselves now, one song and then the next. Maybe make one for a friend and send the link? "
                 "It's free. ❄️"}},
    {"key": "lessonz_real", "tab": "lessonz", "live": _at(2027, 1, 12), "lines": {
        "standard": "🎓 New in LessonZ: pick a time and book a live lesson, and your money is held until it has happened. Or watch recorded "
                    "lessons, part by part.",
        "corey": "🎓 Book a lesson at a time that works and your money sits safe until it really happened. Or watch one part by part at your "
                 "own pace. Learn something, or teach it. 🔥",
        "lilith": "Asking somebody to teach you takes a little trust. In LessonZ you pick a time, and your money is held until the lesson has "
                  "happened. There are recorded lessons too, for going slowly. 🌙",
        "leemy": "🎓 LessonZ, updated. Live: pick a time, money held until it's done. Recorded: video, part by part. Teachers set their hours. 🐒",
        "polly": "🎓 You can pick a time for a lesson now, and your money waits until it has happened. Maybe a recorded one first, a little "
                 "piece at a time? ❄️"}},
    {"key": "opportunitiez_real", "tab": "opportunitiez", "live": _at(2027, 1, 13), "lines": {
        "standard": "💼 New in OpportunitieZ: post what you need with the pay said up front, or answer with your best work. Free both ways.",
        "corey": "💼 Say what you need and what it pays, and the right people come to you. Or show somebody your best work and get picked. "
                 "Free both ways. 🔥",
        "lilith": "Saying what you need out loud is brave. In OpportunitieZ the pay is written down before anybody answers, and answering is a "
                  "few words and something you made. Free both ways. 🌙",
        "leemy": "💼 OpportunitieZ, updated. Post: skill, pay, closing date. Answer: a short note and one piece of work. Free both ways. 🐒",
        "polly": "💼 You can ask for help with your song now, and say what you can give for it. Or maybe you're the one who can help? Free "
                 "both ways. ❄️"}},
    {"key": "messagez_instant", "tab": "messagez", "live": _at(2027, 1, 14), "lines": {
        "standard": "💬 MessageZ is instant now. Double tap a message to love it, and add anything you've made from any app. Free.",
        "corey": "💬 Messages land right away now, you see when they're typing, and you can drop in anything you made from any app. Double tap "
                 "to show love. Free. 🔥",
        "lilith": "Waiting for an answer is the hard part. Messages arrive at once now, you can see somebody writing back, and a double tap says "
                  "you felt it. Free. 🌙",
        "leemy": "💬 MessageZ, updated. Arrives at once. Typing shows. Double tap to react. Attach what you made in any app. Free. 🐒",
        "polly": "💬 Your messages get there right away now. If somebody says something kind, tap it two quick times and they get a heart. "
                 "Free. ❄️"}},
    {"key": "first_answer", "tab": "postz", "live": _at(2027, 1, 15), "lines": {
        "standard": "🙋 New: when somebody's post, thread or job has no answer yet, a few members who fit get asked. Be the first. Free.",
        "corey": "🙋 Nobody should put their work up and hear nothing. Now the people who fit get asked, and you can be the first to show up. "
                 "Free. 🔥",
        "lilith": "Putting your work out and hearing nothing hurts. Now a few people who'd understand it are asked to answer. Sometimes that's "
                  "you. Free. 🌙",
        "leemy": "🙋 No answer yet on a post, thread or job? A few members who fit get asked. At most once a day each. Free. 🐒",
        "polly": "🙋 If somebody shares something and it's all quiet, a few of us get asked to say something nice and true. Maybe you'll be "
                 "first? Free. ❄️"}},
    {"key": "politicz_test", "tab": "profilez", "live": _at(2027, 1, 16), "lines": {
        "standard": "🗳️ New in PoliticZ, on your profile: answer questions on abortion, taxes, religion and more, and see your own platform in "
                    "plain words. Free, and your answers are not saved.",
        "corey": "🗳️ Not sure what you are politically? Answer some real questions on your profile and see what you stand for, in plain words. "
                 "Free, and I don't keep your answers. 🔥",
        "lilith": "You don't have to know the word for what you believe. PoliticZ on your profile asks, and then tells you gently. Free, and "
                  "nothing you answer is kept. 🌙",
        "leemy": "🗳️ PoliticZ test. Questions in, your platform out. On your profile. Free. Answers not saved. 🐒",
        "polly": "🗳️ There's a quiz on your profile about what you think is fair. It tells you what your answers add up to, and then it forgets "
                 "them. Free. ❄️"}},
    {"key": "merchz_orders", "tab": "merchz", "live": _at(2027, 1, 17), "lines": {
        "standard": "🛍️ New in MerchZ: sell a download and buyers get it at once, or ship it and the money is held until it arrives. Every "
                    "order is in one list, and listing is free.",
        "corey": "🛍️ You made something? Sell it. Downloads open the second they pay, and if it ships, the money waits till it lands so "
                 "nobody gets played. Listing is free. 🔥",
        "lilith": "Buying from somebody you don't know takes trust, so MerchZ holds the money until the thing arrives. Downloads open right "
                  "away. Listing your own work is free. 🌙",
        "leemy": "🛍️ MerchZ orders. Downloads: instant. Shipped: money held until it arrives. One list for both sides. Listing is free. 🐒",
        "polly": "🛍️ If you make things, MerchZ can sell them now, and it keeps the money safe until the parcel gets there. Listing is "
                 "free. ❄️"}},
    {"key": "bookz_corey", "tab": "bookz", "live": _at(2026, 12, 26), "when": _read_by_corey, "lines": {
        "standard": "🎧 New in BookZ: summaries in the Corey voice can now be read to you in Corey's own voice, made by AI from a "
                    "recording Corey gave. Free.",
        "corey": "🎧 That's really my voice now. I gave BookZ a recording, AI learned it, and it reads you the books I'd tell you "
                 "about. Pick one and I'll keep you company. Free. 🔥",
        "lilith": "Some books are easier to take in when a person reads them to you. BookZ can do that in Corey's own voice now, made "
                  "by AI from a recording Corey gave. It's free. 🌙",
        "leemy": "🎧 BookZ: Corey's own voice. Made by AI from Corey's recording. It reads summaries in the Corey voice. Free. 🐒",
        "polly": "🎧 BookZ can read to you in Corey's real voice now. AI made it from a recording Corey gave, so it's a bit like a "
                 "friend on the phone. It's free. ❄️"}},
]


def line_for(feature, user):
    """The notice in the voice this member picked for App guides in VoiceZ (Corey until they pick).

    Written by hand, like the app cards: nothing is charged and no model runs. A voice a member made themselves has no
    hand-written line, so it reads as standard.
    """
    from .voicez import resolve
    r = resolve(user, "guide")
    lines = feature["lines"]
    return lines.get(r.key if r.kind == "preset" else "standard") or lines["standard"]


def run_due(now=None):
    """Announce the next feature if one is due. Returns (key, how many were told), or ("", 0)."""
    from .models import FeatureNotice, Notification
    now = now or timezone.now()
    if FeatureNotice.objects.filter(sent_at__gt=now - timedelta(hours=GAP_HOURS)).exists():
        return "", 0
    sent = set(FeatureNotice.objects.values_list("key", flat=True))
    f = next((f for f in FEATURES if f["key"] not in sent and f["live"] <= now and f.get("when", lambda: True)()), None)
    if not f:
        return "", 0
    try:
        with transaction.atomic():
            row = FeatureNotice.objects.create(key=f["key"], sent_at=now)
    except IntegrityError:
        return "", 0
    who = get_user_model().objects.filter(is_active=True, date_joined__lte=now - timedelta(hours=SETTLE_HOURS))
    told = 0
    for u in list(who):
        # One at a time, not in bulk: a bulk insert sends no signal, and the push to a phone hangs off that signal.
        try:
            Notification.objects.create(user=u, kind=KIND, text=line_for(f, u)[:280], item_id=f"new:{f['key']}:{f['tab']}")
            told += 1
        except Exception:       # an account deleted mid-run is not a reason to stop telling the rest
            continue
    FeatureNotice.objects.filter(pk=row.pk).update(told=told)
    return f["key"], told
