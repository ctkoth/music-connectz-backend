"""The shelves BookZ opens with: (title, author, first published), grouped by genre.

Facts only, no summaries. `COVERS` maps a book key to its Open Library cover id. `tools/bookz_covers.py`
suggests ids for a new book; look at them before copying one in. A book missing from it is drawn with a plain cover.
"""
import json
from pathlib import Path

SHELVES = [
    ("Music", [
        ("This Is Your Brain on Music", "Daniel J. Levitin", "2006"),
        ("How Music Works", "David Byrne", "2012"),
    ]),
    ("Music theory", [
        ("Music Theory for Dummies", "Michael Pilhofer and Holly Day", "2007"),
        ("Alfred's Essentials of Music Theory", "Andrew Surmani, Karen Farnum Surmani and Morton Manus", "1998"),
        ("Tonal Harmony", "Stefan Kostka and Dorothy Payne", "1984"),
        ("The Jazz Theory Book", "Mark Levine", "1995"),
        ("Music Theory for Computer Musicians", "Michael Hewitt", "2008"),
    ]),
    ("Songwriting", [
        ("Writing Better Lyrics", "Pat Pattison", "1995"),
        ("How to Write One Song", "Jeff Tweedy", "2020"),
        ("Tunesmith", "Jimmy Webb", "1998"),
        ("Songwriters on Songwriting", "Paul Zollo", "1991"),
        ("The Craft and Business of Songwriting", "John Braheny", "1988"),
    ]),
    ("Music business", [
        ("All You Need to Know About the Music Business", "Donald S. Passman", "1991"),
        ("How to Make It in the New Music Business", "Ari Herstand", "2016"),
        ("Music, Money and Success", "Jeffrey Brabec and Todd Brabec", "1994"),
        ("This Business of Music", "Sidney Shemel and M. William Krasilovsky", "1964"),
        ("The Plain and Simple Guide to Music Publishing", "Randall D. Wixen", "2005"),
    ]),
    ("Music history", [
        ("A History of Western Music", "Donald Jay Grout", "1960"),
        ("The Rest Is Noise", "Alex Ross", "2007"),
        ("The Music of Black Americans", "Eileen Southern", "1971"),
        ("Can't Stop Won't Stop", "Jeff Chang", "2005"),
        ("Deep Blues", "Robert Palmer", "1981"),
        ("The History of Jazz", "Ted Gioia", "1997"),
    ]),
    ("Singing", [
        ("The Contemporary Singer", "Anne Peckham", "2000"),
        ("Set Your Voice Free", "Roger Love", "1999"),
    ]),
    ("Rapping", [
        ("How to Rap", "Paul Edwards", "2009"),
        ("Decoded", "Jay-Z", "2010"),
    ]),
    ("Production and mixing", [
        ("Mixing Secrets for the Small Studio", "Mike Senior", "2011"),
        ("The Mixing Engineer's Handbook", "Bobby Owsinski", "1999"),
    ]),
    ("Art", [
        ("The Story of Art", "E.H. Gombrich", "1950"),
        ("Ways of Seeing", "John Berger", "1972"),
    ]),
    ("Drawing", [
        ("Drawing on the Right Side of the Brain", "Betty Edwards", "1979"),
        ("Figure Drawing for All It's Worth", "Andrew Loomis", "1943"),
    ]),
    ("Marketing", [
        ("This Is Marketing", "Seth Godin", "2018"),
    ]),
    ("Religion and spirituality", [
        ("The World's Religions", "Huston Smith", "1958"),
        ("The Varieties of Religious Experience", "William James", "1902"),
        ("The Bible", "", ""),
        ("The Qur'an", "", "7th century"),
        ("The Bhagavad Gita", "", ""),
        ("Tao Te Ching", "Attributed to Laozi", ""),
        ("The Dhammapada", "", ""),
    ]),
    ("Politics", [
        ("Reflections on the Revolution in France", "Edmund Burke", "1790"),
        ("Rights of Man", "Thomas Paine", "1791"),
    ]),
    ("Self-improvement", [
        ("Atomic Habits", "James Clear", "2018"),
        ("The 7 Habits of Highly Effective People", "Stephen R. Covey", "1989"),
        ("Mindset", "Carol S. Dweck", "2006"),
        ("Deep Work", "Cal Newport", "2016"),
        ("Grit", "Angela Duckworth", "2016"),
        ("How to Win Friends and Influence People", "Dale Carnegie", "1936"),
        ("Essentialism", "Greg McKeown", "2014"),
        ("The Power of Habit", "Charles Duhigg", "2012"),
    ]),
    ("Business", [
        ("Good to Great", "Jim Collins", "2001"),
        ("The Lean Startup", "Eric Ries", "2011"),
        ("Zero to One", "Peter Thiel", "2014"),
        ("Start with Why", "Simon Sinek", "2009"),
        ("The Innovator's Dilemma", "Clayton M. Christensen", "1997"),
        ("Never Split the Difference", "Chris Voss", "2016"),
        ("The Hard Thing About Hard Things", "Ben Horowitz", "2014"),
        ("Built to Last", "Jim Collins and Jerry Porras", "1994"),
    ]),
    ("Money", [
        ("Rich Dad Poor Dad", "Robert T. Kiyosaki", "1997"),
        ("The Psychology of Money", "Morgan Housel", "2020"),
        ("The Intelligent Investor", "Benjamin Graham", "1949"),
        ("The Millionaire Next Door", "Thomas J. Stanley and William D. Danko", "1996"),
        ("A Random Walk Down Wall Street", "Burton G. Malkiel", "1973"),
        ("I Will Teach You to Be Rich", "Ramit Sethi", "2009"),
        ("Think and Grow Rich", "Napoleon Hill", "1937"),
        ("Freakonomics", "Steven D. Levitt and Stephen J. Dubner", "2005"),
    ]),
    ("Psychology", [
        ("Thinking, Fast and Slow", "Daniel Kahneman", "2011"),
        ("Influence", "Robert B. Cialdini", "1984"),
        ("Quiet", "Susan Cain", "2012"),
        ("Man's Search for Meaning", "Viktor E. Frankl", "1946"),
        ("Emotional Intelligence", "Daniel Goleman", "1995"),
        ("Predictably Irrational", "Dan Ariely", "2008"),
        ("Flow", "Mihaly Csikszentmihalyi", "1990"),
        ("The Body Keeps the Score", "Bessel van der Kolk", "2014"),
    ]),
    ("History", [
        ("Sapiens", "Yuval Noah Harari", "2011"),
        ("Guns, Germs, and Steel", "Jared Diamond", "1997"),
        ("The Guns of August", "Barbara W. Tuchman", "1962"),
        ("SPQR", "Mary Beard", "2015"),
        ("The Silk Roads", "Peter Frankopan", "2015"),
        ("A People's History of the United States", "Howard Zinn", "1980"),
        ("A Patriot's History of the United States", "Larry Schweikart and Michael Allen", "2004"),
        ("The Warmth of Other Suns", "Isabel Wilkerson", "2010"),
        ("1776", "David McCullough", "2005"),
    ]),
    ("Science", [
        ("A Brief History of Time", "Stephen Hawking", "1988"),
        ("Cosmos", "Carl Sagan", "1980"),
        ("The Selfish Gene", "Richard Dawkins", "1976"),
        ("On the Origin of Species", "Charles Darwin", "1859"),
        ("Silent Spring", "Rachel Carson", "1962"),
        ("A Short History of Nearly Everything", "Bill Bryson", "2003"),
        ("The Gene", "Siddhartha Mukherjee", "2016"),
        ("The Structure of Scientific Revolutions", "Thomas S. Kuhn", "1962"),
    ]),
    ("Philosophy", [
        ("The Art of War", "Sun Tzu", "5th century BC"),
        ("Meditations", "Marcus Aurelius", "2nd century"),
        ("The Republic", "Plato", "4th century BC"),
        ("Beyond Good and Evil", "Friedrich Nietzsche", "1886"),
        ("The Prince", "Niccolò Machiavelli", "1532"),
        ("Walden", "Henry David Thoreau", "1854"),
        ("The Myth of Sisyphus", "Albert Camus", "1942"),
        ("Sophie's World", "Jostein Gaarder", "1991"),
    ]),
    ("Biography", [
        ("Steve Jobs", "Walter Isaacson", "2011"),
        ("Becoming", "Michelle Obama", "2018"),
        ("Long Walk to Freedom", "Nelson Mandela", "1994"),
        ("The Diary of a Young Girl", "Anne Frank", "1947"),
        ("Educated", "Tara Westover", "2018"),
        ("Shoe Dog", "Phil Knight", "2016"),
        ("Born a Crime", "Trevor Noah", "2016"),
        ("I Know Why the Caged Bird Sings", "Maya Angelou", "1969"),
    ]),
    ("Health", [
        ("Why We Sleep", "Matthew Walker", "2017"),
        ("Breath", "James Nestor", "2020"),
        ("Outlive", "Peter Attia", "2023"),
        ("Being Mortal", "Atul Gawande", "2014"),
        ("Spark", "John J. Ratey", "2008"),
        ("In Defense of Food", "Michael Pollan", "2008"),
        ("Born to Run", "Christopher McDougall", "2009"),
        ("When Breath Becomes Air", "Paul Kalanithi", "2016"),
    ]),
    ("Fiction", [
        ("Pride and Prejudice", "Jane Austen", "1813"),
        ("The Great Gatsby", "F. Scott Fitzgerald", "1925"),
        ("To Kill a Mockingbird", "Harper Lee", "1960"),
        ("Frankenstein", "Mary Shelley", "1818"),
        ("Crime and Punishment", "Fyodor Dostoevsky", "1866"),
        ("Beloved", "Toni Morrison", "1987"),
        ("Moby-Dick", "Herman Melville", "1851"),
        ("One Hundred Years of Solitude", "Gabriel García Márquez", "1967"),
    ]),
    ("Sci-fi and fantasy", [
        ("Dune", "Frank Herbert", "1965"),
        ("Nineteen Eighty-Four", "George Orwell", "1949"),
        ("The Hobbit", "J.R.R. Tolkien", "1937"),
        ("Brave New World", "Aldous Huxley", "1932"),
        ("The Left Hand of Darkness", "Ursula K. Le Guin", "1969"),
        ("Fahrenheit 451", "Ray Bradbury", "1953"),
        ("Neuromancer", "William Gibson", "1984"),
        ("Kindred", "Octavia E. Butler", "1979"),
    ]),
    ("Mystery", [
        ("The Hound of the Baskervilles", "Arthur Conan Doyle", "1902"),
        ("And Then There Were None", "Agatha Christie", "1939"),
        ("The Big Sleep", "Raymond Chandler", "1939"),
        ("Gone Girl", "Gillian Flynn", "2012"),
        ("The Name of the Rose", "Umberto Eco", "1980"),
        ("Rebecca", "Daphne du Maurier", "1938"),
        ("The Moonstone", "Wilkie Collins", "1868"),
        ("The Girl with the Dragon Tattoo", "Stieg Larsson", "2005"),
    ]),
]
GENRES = [g for g, _ in SHELVES]

# Holy books, by title key, as shelved or as search commonly returns them. They are always told in the neutral voice:
# a character, or a member's own voice, is not put between anybody and their scripture.
SCRIPTURE = {
    "the-bible", "bible", "holy-bible", "the-holy-bible", "the-new-testament", "new-testament", "the-old-testament",
    "old-testament", "the-qur-an", "qur-an", "quran", "the-quran", "the-holy-quran", "the-holy-qur-an", "holy-quran", "holy-qur-an",
    "koran", "the-koran", "the-bhagavad-gita", "bhagavad-gita", "tao-te-ching", "dao-de-jing", "the-dhammapada", "dhammapada",
    "the-torah", "torah", "tanakh", "the-talmud", "talmud", "the-upanishads", "upanishads", "the-vedas", "guru-granth-sahib",
    "the-book-of-mormon", "book-of-mormon",
}

_FILE = Path(__file__).with_name("bookz_covers.json")
COVERS = json.loads(_FILE.read_text()) if _FILE.exists() else {}
