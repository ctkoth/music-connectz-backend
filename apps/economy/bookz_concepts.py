"""What a shelf book is good for HERE: {book key: [(idea, what to do with it, tab)]}.

The idea is the book's, put in our own words; the second line is ours, and only names things that app really does. A book
with nothing honest to say about making music is left out, and the screen then shows nothing. That includes scripture:
nobody's holy book is a tip for an app.
"""
APPS = {
    "arsenal": "Arsenal", "battlez": "BattleZ", "breathz": "BreathZ", "chordz": "ChordZ", "collabz": "CollabZ",
    "distributez": "DistributeZ", "genrez": "GenreZ", "habitz": "HabitZ", "imagez": "ImageZ",
    "instrumentalconnectz": "Instrumental ConnectZ", "intuition": "Intuition", "journalz": "JournalZ", "labelz": "LabelZ",
    "metz": "MetZ", "mixconnectz": "Mix ConnectZ", "playlistz": "PlaylistZ", "postz": "PostZ", "producez": "ProduceZ",
    "profilez": "ProfileZ", "rapz": "RapZ", "royaltiez": "RoyaltieZ", "sentencez": "SentenceZ", "singz": "SingZ",
    "songz": "SongZ", "statsz": "StatsZ",
}

CONCEPTS = {
    # Music
    "this-is-your-brain-on-music": [
        ("Listeners enjoy guessing what comes next, and being surprised now and then.", "Send a finished song and read its opening and replay scores.", "songz"),
        ("Rhythm is felt in the body before it is thought about.", "Read the groove score on your beat before you change its sounds.", "producez")],
    "how-music-works": [
        ("Music takes the shape of the place it will be heard in.", "Decide where the song will be played, then master it to match a song that works there.", "mixconnectz")],
    # Music theory
    "music-theory-for-dummies": [
        ("A key is a small set of notes that belong together.", "Pick one key, hear its scale and chords, and write with only those.", "chordz")],
    "alfred-s-essentials-of-music-theory": [
        ("Note values are fractions of a steady beat.", "Set a slow tempo and clap each note value over the subdivisions.", "metz")],
    "tonal-harmony": [
        ("Chords have jobs: some feel like home, some pull back to it.", "Play a key's chords and listen for which ones want to resolve.", "chordz"),
        ("A progression is a plan for tension and release.", "Lay a progression down as a chord bed and sing over it.", "intuition")],
    "the-jazz-theory-book": [
        ("Every chord suggests scales to improvise with.", "Hear a chord, then a scale in the same key, and try a line over both.", "chordz")],
    "music-theory-for-computer-musicians": [
        ("Theory is easier to learn on a grid of notes you can move.", "Make a loop in one key, download the MIDI and read its notes in your DAW.", "instrumentalconnectz")],
    # Songwriting
    "writing-better-lyrics": [
        ("Write from the senses: what is seen, heard, touched, tasted and smelled.", "Write ten minutes on one object, then ask the coach to score it as lyrics.", "sentencez"),
        ("A chorus should mean more each time it comes back.", "Put your verses side by side and check each one changes how the chorus reads.", "sentencez")],
    "how-to-write-one-song": [
        ("Aim to write one song, not to be a songwriter.", "Track one small writing habit and tally the days you did it.", "habitz")],
    "tunesmith": [
        ("Melody, words and chords have to agree about the feeling.", "Change the chords under the same lyric and hear the feeling move.", "intuition")],
    "songwriters-on-songwriting": [
        ("Great writers work in very different ways, so learn your own.", "After each song, note how it started and what unstuck it.", "journalz")],
    "the-craft-and-business-of-songwriting": [
        ("Writing a song and placing it are two separate skills.", "Get a listener's read on the finished song before you pitch it.", "songz")],
    # Music business
    "all-you-need-to-know-about-the-music-business": [
        ("Know what a contract asks of you before you sign it.", "Read every term of an offer here first, and take it to a lawyer.", "labelz"),
        ("Settle who owns what before the money arrives.", "Name everyone on the deal and what each part is worth.", "collabz")],
    "how-to-make-it-in-the-new-music-business": [
        ("Independent artists build a base of real fans, not only streams.", "Post the work and answer the people who rate and comment.", "postz"),
        ("A release is a project with a checklist.", "Fill a release and clear everything it says is missing.", "distributez")],
    "music-money-and-success": [
        ("One song can earn in several separate ways.", "See what each of your tracks earns, and the rule behind it.", "royaltiez")],
    "this-business-of-music": [
        ("The music industry runs on written agreements.", "Put the split in writing before the first session.", "collabz")],
    "the-plain-and-simple-guide-to-music-publishing": [
        ("The song and the recording of it are two different things to own.", "Agree the split with your co-writers before you submit the release.", "collabz")],
    # Music history
    "a-history-of-western-music": [
        ("Styles grow by answering the ones before them.", "Build a playlist that walks from an old piece to a new one it shaped.", "playlistz")],
    "the-rest-is-noise": [
        ("What one generation calls noise, the next calls music.", "Put one sound you find ugly in a beat and see how it scores.", "producez")],
    "the-music-of-black-americans": [
        ("Much of popular music grows from Black American traditions.", "Trace one song you love back through its roots, as a playlist.", "playlistz")],
    "can-t-stop-won-t-stop": [
        ("Hip-hop grew out of a place, its parties and its people.", "Open a cypher anyone can enter.", "battlez"),
        ("A scene makes artists as much as artists make a scene.", "Find members who work in your genre and message one.", "genrez")],
    "deep-blues": [
        ("Feeling can live in the notes between the notes.", "Record a line with bends and slides and read your pitch and tone scores.", "singz")],
    "the-history-of-jazz": [
        ("Jazz players learn by trading ideas in the same room.", "Challenge someone and answer their verse with yours.", "battlez")],
    # Rapping
    "how-to-rap": [
        ("Flow is rhythm and rhyme working together, apart from what you say.", "Record the same verse with two flows and compare the scores.", "rapz"),
        ("Plan where you breathe as carefully as what you say.", "Warm up your breath, then mark the breaths in your verse.", "breathz")],
    "decoded": [
        ("A good verse carries a second meaning under the first.", "Write out what every line means, and rework any that means only one thing.", "sentencez")],
    # Singing
    "the-contemporary-singer": [
        ("Steady breath is what holds a note up.", "Do a breathing pattern before you sing.", "breathz"),
        ("Practise with a plan, not only by singing songs.", "Record a take, then work on the one drill it gives you.", "singz")],
    "set-your-voice-free": [
        ("Smooth singing means crossing from chest to head voice without a break.", "Record a slow slide through your break and listen back.", "singz")],
    # Production and mixing
    "mixing-secrets-for-the-small-studio": [
        ("Compare your mix with records you trust, all the way through.", "Score your instrumental against a song you want to sound like.", "producez"),
        ("Balance the levels before you reach for effects.", "Set the faders first, with every effect off.", "arsenal")],
    "the-mixing-engineer-s-handbook": [
        ("A mix has parts to check: balance, panorama, frequency range, depth, dynamics and interest.", "Go through your session one part at a time.", "arsenal")],
    # Art and drawing
    "the-story-of-art": [
        ("Each age solved the problem of picturing the world its own way.", "Borrow one period's palette for your next cover.", "imagez")],
    "ways-of-seeing": [
        ("What sits beside a picture changes what the picture says.", "Try your cover art with two different titles on it.", "imagez")],
    "drawing-on-the-right-side-of-the-brain": [
        ("Draw what is in front of you, not the symbol you remember.", "Sketch your cover from life, then finish it in layers.", "imagez")],
    "figure-drawing-for-all-it-s-worth": [
        ("A figure is built from simple forms before any detail.", "Block in big shapes on one layer and draw over them on the next.", "imagez")],
    # Business and marketing
    "this-is-marketing": [
        ("Pick the smallest group you can serve well and make it for them.", "Say on your profile who your music is for.", "profilez")],
    "good-to-great": [
        ("Do the thing you can be best at, enjoy, and earn from.", "Compare your scores across every coach and lean into the strongest.", "statsz")],
    "the-lean-startup": [
        ("Put out a small version, learn from it, then improve it.", "Post a rough version and let the ratings and comments shape the next.", "postz")],
    "influence": [
        ("People look to other people when they are unsure.", "Post work people can rate, so a stranger sees real opinions of it.", "postz")],
    # History, religion, politics: only where the book speaks to making things
    "the-silk-roads": [
        ("Ideas travelled along trade routes with the goods.", "Find someone who works in a genre you never have.", "genrez")],
    "the-varieties-of-religious-experience": [
        ("Private experience is worth describing closely, in plain detail.", "Write one moment that changed you. It could be a song.", "journalz")],
    "the-republic": [
        ("Plato held that the modes music is written in shape the listener's character.", "Play the same root in different scales and name what each one feels like.", "chordz")],
    "rights-of-man": [
        ("Paine wrote politics in words ordinary readers used.", "Take your most tangled lines and say them plainly.", "sentencez")],
}
