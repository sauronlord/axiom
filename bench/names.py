"""Pages full of near-identical names: python bench/names.py [second|third]
The answers were read off the pages before the engine was run on them. The first line quoted must be about the
right thing. None means the page does not cover what was named, so the engine must say so and quote nothing."""
import asyncio, re, sys
sys.path.insert(0, ".")
from engine import rank
from engine.fetch import Fetcher
W = "https://en.wikipedia.org/wiki/"
STATES, GDP, PI = W + "List_of_U.S._states_and_territories_by_area", W + "List_of_countries_by_GDP_(nominal)", W + "Raspberry_Pi"
GH = "https://docs.github.com/en/billing/concepts/product-billing/github-actions"
FLY, PG = "https://fly.io/docs/about/pricing/", "https://www.postgresql.org/docs/current/datatype-numeric.html"
R2, S3 = "https://developers.cloudflare.com/r2/pricing/", "https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html"
FIRST = [
    (STATES, "total area of Virginia", r"(?<!West )Virginia\W+110,787"),
    (STATES, "total area of West Virginia", r"West Virginia\W+62,756"),
    (GDP, "GDP of Guinea", r"(?<!New )(?<!Equatorial )Guinea\W+45,307"),
    (GDP, "GDP of Niger", r"Niger\W+23,367"),
    (GDP, "nominal GDP of South Sudan", r"South Sudan\W+7,983"),
    (GDP, "GDP of Papua New Guinea", r"Papua New Guinea\W+36,296"),
    (GDP, "GDP of Atlantis", None),
    (PG, "range of serial type", r"(?<!big)(?<!small)serial\W+4 bytes"),
    (PG, "storage size of bigserial", r"bigserial\W+8 bytes"),
    (GH, "GitHub Free for organizations artifact storage included", r"GitHub Free for organizations\W+500 MB"),
    (GH, "GitHub Pro artifact storage included", r"GitHub Pro\W+1 GB"),
    (FLY, "price of shared-cpu-2x machine with 2GB RAM per month", r"shared-cpu-2x\D+2GB\D+13\.39"),
    (FLY, "price of performance-2x machine per month", r"performance-2x\D+4GB\D+66\.00"),
    (R2, "Class B operations price Standard storage", r"Class B Operations\W+\$0\.36"),
    (PI, "Raspberry Pi 500 RAM and processor", r"Pi 500 \(2024\)"),
    (PI, "Raspberry Pi 500+ RAM", r"Pi 500\+ \(2025\)"),
    (PI, "how much RAM does the Raspberry Pi 5 have", r"Pi 5 (?:\(2023\)|was released in October 2023|expands this further)"),
    (PI, "Raspberry Pi 7 RAM", None),
    (S3, "S3 One Zone-IA number of Availability Zones data is stored in", r"One Zone-IA\W.{0,60}only one Availab|One Zone-IA .*99\.5%, 1, "),
]
AI, SUPA, NEON = "https://developers.cloudflare.com/workers-ai/platform/pricing/", "https://supabase.com/docs/guides/platform/compute-and-disk", "https://neon.com/docs/introduction/plans"
RIVERS, METRO, SIZES = W + "List_of_rivers_by_length", W + "List_of_metro_systems", W + "List_of_Solar_System_objects_by_size"
SECOND = [  # written after the names work was finished; the first run is the honest one
    (AI, "price of llama-3.2-1b-instruct per M input tokens", r"llama-3\.2-1b-instruct\W+\$0\.027"),
    (AI, "llama-3.1-8b-instruct input token price", r"llama-3\.1-8b-instruct\W+\$0\.282"),
    (AI, "llama-3.1-8b-instruct-awq input token price", r"8b-instruct-awq\W+\$0\.123"),
    (AI, "llama-3.7-8b-instruct input token price", None),
    (SUPA, "Large compute size memory", r"(?m)^(?:Exact match: )?\W*Large\W.*8 GB"),
    (SUPA, "2XL compute hourly price", r"(?<!\d)2XL\W+0\.562"),
    (SUPA, "XL compute hourly price", r"(?<!\d)XL\W+0\.2877"),
    (SUPA, "12XL compute memory", r"12XL.*192 GB"),
    (RIVERS, "length of the Blue Nile", r"Blue Nile\W+1,600"),
    (RIVERS, "length of the Nile", r"(?<!Blue )(?<!White )Nile . White Nile"),
    (RIVERS, "length of the Niger river", r"Niger\W+4,200"),
    (METRO, "Shenyang Metro system length", r"Shenyang Metro.*216\.7"),
    (METRO, "Shenzhen Metro number of stations", r"Shenzhen Metro.*339"),
    (METRO, "Pittsford Metro number of stations", None),
    (SIZES, "radius of Titan", r"Titan Saturn VI\W.*2 574"),
    (SIZES, "radius of Titania", r"Titania Uranus III.*788\.4"),
    (SIZES, "mean radius of Rhea", r"Rhea Saturn V\W.*764"),
    (NEON, "Launch plan compute rate per CU-hour", r"(?i)launch.{0,60}\$0\.106|\$0\.106.{0,30}Launch"),
    (NEON, "how many projects on the Free plan", r"Free\W.{0,60}100 projects"),
]

PEAKS, LAKES, AIR = W + "List_of_highest_mountains_on_Earth", W + "List_of_lakes_by_area", W + "List_of_busiest_airports_by_passenger_traffic"
MYSQL, PY, SLACK = "https://dev.mysql.com/doc/refman/8.4/en/integer-types.html", "https://devguide.python.org/versions/", "https://docs.slack.dev/apis/web-api/rate-limits"
DO, RTX = "https://docs.digitalocean.com/products/droplets/details/pricing/", W + "GeForce_RTX_40_series"
THIRD = [  # written after fixing what the second set showed; the first run is the honest one
    (PEAKS, "height of Gasherbrum I", r"Gasherbrum I Hidden.*8,080"),
    (PEAKS, "height of Gasherbrum II", r"Gasherbrum II K4.*8,035"),
    (PEAKS, "height of Gasherbrum IV", r"Gasherbrum IV K3.*7,932"),
    (PEAKS, "Annapurna II prominence", r"Annapurna II\W.*2,437"),
    (LAKES, "surface area of Lake Victoria", r"Victoria\W.*59,940"),
    (LAKES, "surface area of Lake Michigan", r"Michigan, United.*57,800"),
    (LAKES, "maximum depth of Lake Ontario", r"Ontario, Canada.*244 m"),
    (LAKES, "surface area of Lake Zorkul Minor", None),
    (AIR, "Istanbul Airport passengers 2025", r"Istanbul Airport.*84,437,710"),
    (AIR, "Istanbul Sabiha Gokcen International Airport passengers 2025", r"Sabiha G.*48,420,757"),
    (MYSQL, "INT storage bytes", r"(?<![A-Z])INT\W+4\W"),
    (MYSQL, "MEDIUMINT maximum value unsigned", r"MEDIUMINT\W+3.*16777215"),
    (PY, "Python 3.13 end of life", r"3\.13\W+PEP 719.*2029-10"),
    (PY, "Python 3.1 end of life", r"(?<![\d.])3\.1\W+PEP 375"),
    (SLACK, "Web API Tier 3 requests per minute", r"Web API Tier 3.*50\+"),
    (SLACK, "Web API Tier 7 requests per minute", None),
    (DO, "General Purpose vCPU hourly rate v5", r"General Purpose vCPU.*0\.028"),
    (RTX, "RTX 4080 launch price", r"4080(?! Super)(?! 12GB).{0,60}1,?199|1,?199.{0,40}4080"),
    (RTX, "RTX 4095 launch price", None),
]


async def main():
    f = Fetcher(); ok = n = 0
    for url, q, want in THIRD if "third" in sys.argv else SECOND if "second" in sys.argv else FIRST:
        try: p = await f.page(url)
        except Exception as e: print("SKIP", q, repr(e)); continue
        o = rank.outline(p, q, 40)[0]; s = rank.get_slice(p, o["slice_id"]); quoted = "~" in o["slice_id"]
        gone = getattr(rank, "missing_names", lambda *a: [])(p, q)
        said = o["title"] + " " + s.content if quoted else s.content
        good = bool(gone) and not quoted if want is None else not gone and bool(re.search(want, said, re.S))
        n += 1; ok += good
        print("OK  " if good else "MISS", q, "" if good else f"\n       missing={gone} {o['title'][:200]!r}")
    print(ok, "of", n, "about the right thing"); await f.close()
if __name__ == "__main__":
    asyncio.run(main())
