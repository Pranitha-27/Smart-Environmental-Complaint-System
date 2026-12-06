"""
Generate a realistic synthetic text dataset for the text classifier.

Run:  python scripts/generate_text_data.py
Out:  data/text/complaints.csv  (columns: description,type, >=150 rows per class)

Why synthetic data?  Public datasets of real complaint text are rare and often
not redistributable. Templates + random local names/wording give varied but
reproducible training text (random.seed(42)) that mirrors how citizens write.
"""
import csv
import random
from pathlib import Path

random.seed(42)  # reproducible dataset

ROOT = Path(__file__).resolve().parents[1]
OUT_FILE = ROOT / "data" / "text" / "complaints.csv"
PER_CLASS = 190          # target rows per class (>=150 required)

PLACES = [
    "Indiranagar", "Koramangala", "BTM Layout", "Jayanagar", "Whitefield",
    "HSR Layout", "Marathahalli", "Hebbal", "Yelahanka", "RT Nagar",
    "Malleshwaram", "Rajajinagar", "Basavanagudi", "JP Nagar", "Banashankari",
    "Electronic City", "Kalyan Nagar", "Frazer Town", "Shivajinagar", "Ulsoor",
    "Bellandur", "Sarjapur Road", "Magadi Road", "Mysore Road", "Hosur Road",
    "Thanisandra", "Horamavu", "Ramamurthy Nagar", "Vijayanagar", "Girinagar",
]
DAYS = ["3 days", "one week", "two weeks", "a month", "several days", "10 days"]
COLOURS = ["black", "dark green", "brownish", "yellowish", "reddish"]
TIMES = ["every night", "late at night", "since Monday", "all day",
         "during early morning", "on weekends"]
SOURCES = ["the factory", "a construction site", "the restaurant next door",
           "the apartment complex", "the workshop", "the nearby mill"]

TEMPLATES = {
    "Waste Dumping": [
        "Garbage has not been collected from {place} for {days} and the bins are overflowing",
        "Someone is dumping construction debris and household waste on the empty plot in {place}",
        "Garbage bags are thrown on the footpath near the park in {place}, terrible smell",
        "Street corners in {place} are full of litter and rotten waste, please arrange pickup",
        "Food stalls in {place} throw their waste on the road every evening and dogs spread it",
        "A truck unloaded mixed waste near the lake road in {place} last night",
        "The community bin in {place} has not been cleared for {days}, waste spills onto the road",
        "People dump garden waste and plastic in the storm water drain in {place}, it is blocked",
        "There is a mountain of garbage near the bus stop in {place} and it stinks badly",
        "Stray dogs are digging through uncollected trash in {place} because pickup stopped {days} ago",
    ],
    "Water Pollution": [
        "The lake water in {place} has turned {colour} and gives off a terrible foul smell",
        "Sewage water is flowing directly into the lake at {place}, the water is contaminated",
        "Foam is floating on the water body near {place}, probably chemical waste from upstream",
        "The well water in {place} looks dirty and contaminated, people fear disease",
        "Dead fish are floating on the lake near {place}, the pollution has killed them",
        "Apartments in {place} release untreated waste water into the storm drain daily",
        "The canal near {place} is covered with oil and chemical waste from industries",
        "Washing units on the lake road in {place} discharge soapy polluted water into the water body",
        "The pond in {place} is full of plastic waste and the water is turning {colour}",
        "Factory effluents are mixing with the lake near {place} and the water smells chemical",
    ],
    "Air Pollution": [
        "Thick black smoke is coming from {source} in {place} all day",
        "The air in {place} smells of chemicals and dust, people have breathing problems",
        "{source} in {place} burns plastic waste and toxic smoke drifts into our homes",
        "Heavy dust pollution from the construction site in {place}, we cannot open windows",
        "Vehicles queue and release smoke near the school in {place}, air quality is very poor",
        "There is a strong chemical smell in the air in {place} since {days}",
        "Burning of garbage in {place} {times} creates dangerous smoke",
        "Stone crushers near {place} cover the whole area in dust and smog",
        "The air around {source} in {place} is full of fumes and children keep coughing",
        "Waste burning around {place} {times} has made the air unbreathable",
    ],
    "Noise Pollution": [
        "Loudspeakers from the temple function in {place} blast {times} till midnight",
        "Construction work in {place} starts at 6 am with drilling and hammering {times}",
        "The bar in {place} plays loud music {times} and nobody can sleep",
        "Constant honking at the traffic junction in {place} is unbearable {times}",
        "A DJ setup with huge speakers operates in {place} {times} beyond permitted hours",
        "The generator at {source} in {place} makes a deafening noise {times}",
        "Factory machines in {place} run {times} with a very loud humming noise",
        "Marriage halls in {place} use high volume sound systems {times} breaking noise rules",
        "Night road work in {place} creates jackhammer noise {times}",
        "Train horns near the railway crossing in {place} disturb students {times}",
    ],
    "Sewage Overflow": [
        "The open drain in {place} is overflowing and sewage water has entered the street",
        "The sewer manhole in {place} is blocked and overflowing {times}",
        "Stagnant sewage water covers half the road in {place}, mosquito breeding has started",
        "The drainage line in {place} burst and waste water is flooding the lane for {days}",
        "Toilet waste water is overflowing near the bus stand in {place}, unbearable smell",
        "The storm water drain in {place} is choked with sewage and overflows whenever it rains",
        "Sewage from the apartment complex in {place} is overflowing onto the footpath",
        "An open gutter in {place} has been overflowing for {days}, children cannot walk to school",
        "The underground drainage in {place} is overflowing and the whole area smells of sewage",
        "A blocked sewer chamber in {place} {times} pushes sewage back into our homes",
    ],
    "Irrelevant": [
        "What is the capital city of India?",
        "Happy birthday anna, see you at the party tonight",
        "Best discount offer, click this link to buy cheap phones now",
        "asdf jkl qwerty 12345 hello world",
        "Can you tell me tomorrow's weather forecast please",
        "I want to book a cab to the airport right now",
        "Nice app, how do I change my profile picture here?",
        "Free recharge coupon for the first 100 users, share with friends",
        "The office meeting moved to 4 pm, please join on time",
        "Who won the cricket match yesterday?",
        "Please unsubscribe me from this service",
        "Testing testing, is this thing working?",
        "Ordered pizza to {place} but it never arrived, so angry right now",
        "Looking for a rented flat near {place}, any suggestions?",
        "Can someone share the syllabus for the {place} college exam",
        "Today's match between India and Australia was thrilling",
        "Happy new year to everyone in this group",
        "Where can I learn guitar classes near {place}",
        "My wifi has been down since {days}, customer care is not responding",
        "Reminder: pay the electricity bill before the weekend",
        "This app looks great, who designed it?",
        "Send me the notes from yesterday's class",
        "Anyone travelling from {place} to the airport tomorrow morning?",
        "I love this song, play it again",
    ],
}


def expand(templates):
    """Build every concrete sentence we can make from the templates."""
    sentences = set()
    for tmpl in templates:
        if "{" in tmpl:
            for place in PLACES:
                s = tmpl.replace("{place}", place)
                s = s.replace("{days}", random.choice(DAYS))
                s = s.replace("{colour}", random.choice(COLOURS))
                s = s.replace("{times}", random.choice(TIMES))
                s = s.replace("{source}", random.choice(SOURCES))
                sentences.add(s)
        else:
            sentences.add(tmpl)
    return sorted(sentences)


def main():
    rows = []
    for ctype, templates in TEMPLATES.items():
        pool = expand(templates)
        if len(pool) < PER_CLASS:
            # top up by re-sampling with a small wording variation
            extra = []
            base = [t for t in templates if "{" in t] or templates
            while len(pool) + len(extra) < PER_CLASS:
                s = random.choice(base)
                s = s.replace("{place}", random.choice(PLACES))
                s = s.replace("{days}", random.choice(DAYS))
                s = s.replace("{colour}", random.choice(COLOURS))
                s = s.replace("{times}", random.choice(TIMES))
                s = s.replace("{source}", random.choice(SOURCES))
                extra.append(s)
            pool = pool + extra
        random.shuffle(pool)
        for text in pool[:PER_CLASS]:
            rows.append((text, ctype))

    random.shuffle(rows)                       # mix classes in the CSV
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["description", "type"])
        writer.writerows(rows)

    counts = {}
    for _, ctype in rows:
        counts[ctype] = counts.get(ctype, 0) + 1
    print(f"Wrote {len(rows)} rows to {OUT_FILE}")
    for ctype, n in sorted(counts.items()):
        print(f"  {ctype:18s} {n}")


if __name__ == "__main__":
    main()
