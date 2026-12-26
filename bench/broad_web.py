"""Questions about the live web for bench/broad.py. Ours, not the hackathon's.

Each entry: (searches, facts, right source, pages that prove the facts). A search is words, or (words, role).
`python bench/broad.py check` opens the proving pages and looks for every fact, so a wrong expectation is found before it is used.
"""
from bench.agent import day

W = "https://en.wikipedia.org/wiki/"
RFC = "https://www.rfc-editor.org/rfc/rfc{}.html"
LAW = "https://www.law.cornell.edu/supremecourt/text/{}/{}"
COURT = r"case\.law|justia|cornell|courtlistener|oyez|loc\.gov|findlaw|supremecourt|casetext|openjurist|tile\.loc"


def filing(who, cik, period, item, value):
    return ([f"{who} {period} Form 10-K Consolidated Balance Sheets {item}"], [value], r"sec\.gov|q4cdn|investor|" + who.split()[0].lower(), [f"https://data.sec.gov/api/xbrl/companyconcept/{cik}.json"])


def rfc(n, ask, *facts):
    return ([f"RFC {n} {ask}"], list(facts), rf"(?i)rfc-?{n}|ietf|rfc-editor", [RFC.format(n)])


def case(name, vol, page, ask, fact):
    return ([f"{name} {vol} U.S. {page} {ask}"], [fact], COURT, [LAW.format(vol, page)])


def release(name, when, site, now, before, proofs):
    return ([f"newest {name} first stable release as of {when} {site}", f"previous to newest {name} first stable release as of {when} {site}"], [day(*now), day(*before)], ".", proofs)


def roles(ask, source, finance, engineering, security, proofs):
    return ([(ask, "finance"), (ask, "engineering"), (ask, "security")], [finance, engineering, security], source, proofs)


def each(ask, source, finance, engineering, security, proofs):
    return ([(ask, "finance"), (ask, "engineering"), (ask, "security")], finance + engineering + security, source, proofs, {"each": (finance, engineering, security)})


WEB = {
    "steps": [  # facts from two or three pages; the last part names the body whose own page must state a fact
        (["Sydney Opera House architect design", "biography birth year of the architect who designed the Sydney Opera House", "Sydney Opera House officially opened year history"], ["Utzon", "1918", "1973"], ".", [W + "J%C3%B8rn_Utzon", "https://www.sydneyoperahouse.com/our-story"], {"own": [("1973", "sydneyoperahouse")]}),
        (["Nancy Grace Roman Space Telescope NASA namesake origin of name", "birth year of the astronomer the Nancy Grace Roman Space Telescope is named for biography", "Kepler space telescope NASA launch year mission history"], ["Roman", "1925", "2009"], ".", [W + "Nancy_Roman", W + "Kepler_space_telescope"], {"own": [("2009", r"nasa\.gov")]}),
        (["chemical element meitnerium namesake origin of name", "birth year of the physicist the element meitnerium is named for biography", "Nobel chemistry discovery of nuclear fission laureate prize year"], ["Meitner", "1878", "Hahn", "1944"], ".", [W + "Lise_Meitner", W + "Otto_Hahn"], {"own": [("1944", r"nobelprize\.org")]}),
        (["polar ship Fram designer naval architect", "biography birth year of the naval architect who designed the ship Fram", "Fram Museum Oslo opening year history"], ["Colin Archer", "1832", "1936"], ".", [W + "Colin_Archer", W + "Fram_Museum"], {"own": [("1936", "frammuseum")]}),
        (["Mount Rushmore sculptor design", "birth year of the sculptor who designed Mount Rushmore biography", "Grand Canyon National Park established year National Park Service history"], ["Borglum", "1867", "1919"], ".", [W + "Gutzon_Borglum", W + "Grand_Canyon_National_Park"], {"own": [("1919", r"nps\.gov")]}),
        (["longest river in Australia namesake", "birth year of the man the longest river in Australia is named after", "University of Sydney founded year history"], ["George Murray", "1772", "1850"], ".", [W + "Murray_River", W + "George_Murray_(British_Army_officer)", W + "University_of_Sydney"], {"own": [("1850", r"sydney\.edu\.au")]}),
        (["highest mountain in Canada namesake geologist", "birth year of the geologist the highest mountain in Canada is named after", "University of Toronto founded year history"], ["William Edmond Logan", "1798", "1827"], ".", [W + "Mount_Logan", W + "William_Edmond_Logan", W + "University_of_Toronto"], {"own": [("1827", r"utoronto\.ca")]}),
        (["largest lake in Africa by area namesake", "Makerere University year founded history", "birth year of the queen the largest lake in Africa is named after"], ["Queen Victoria", "1922", "1819"], ".", [W + "Lake_Victoria", W + "Queen_Victoria", W + "Makerere_University"], {"own": [("1922", r"mak\.ac\.ug")]}),
        (["Nobel chemistry green fluorescent protein Kyoto born laureate discovery", "Nobel chemistry green fluorescent protein New York born co-laureate date of birth"], ["Shimomura", "1928", "(?i)jellyfish", r"1947|1952"], ".", ["https://www.nobelprize.org/prizes/chemistry/2008/shimomura/facts/", "https://www.nobelprize.org/prizes/chemistry/2008/chalfie/facts/"]),
        (["Nobel medicine HIV discovery Paris born co-laureate birth", "Nobel medicine Gelsenkirchen born laureate cervical cancer virus birth"], ["Barr", "1947", "Hausen", "1936", "(?i)lymph|retrovirus", "(?i)DNA|tumou?r"], ".", ["https://www.nobelprize.org/prizes/medicine/2008/barre-sinoussi/facts/", "https://www.nobelprize.org/prizes/medicine/2008/hausen/facts/"]),
        (["Guggenheim Museum Bilbao architect design", "biography birth year of the architect who designed the Guggenheim Museum Bilbao", "Guggenheim Museum Bilbao opening year official history"], ["Gehry", "1929", "1997"], ".", [W + "Frank_Gehry", W + "Guggenheim_Museum_Bilbao"], {"own": [("1997", r"guggenheim")]}),
        (["Millau Viaduct architect design", "biography birth year of the architect who designed the Millau Viaduct", "Akashi Kaikyo Bridge opening year bridge history"], ["Foster", "1935", "1998"], ".", [W + "Norman_Foster,_Baron_Foster_of_Thames_Bank", W + "Akashi_Kaikyo_Bridge"], {"own": [("1998", r"jb-honshi")]}),
        (["braille writing system inventor namesake", "birth year of the inventor braille is named after biography", "Perkins School for the Blind founded year history"], ["Louis Braille", "1809", "1829"], ".", [W + "Louis_Braille", W + "Perkins_School_for_the_Blind"], {"own": [("1829", r"perkins\.org")]}),
        (["Maracan\u00e3 Stadium official name namesake journalist", "birth year of the journalist the Maracan\u00e3 Stadium is named after", "Vasa Museum Stockholm opening year history"], ["M[a\u00e1]rio (?:Rodrigues )?Filho", "1908", "1990"], ".", [W + "M%C3%A1rio_Filho", W + "Vasa_Museum"], {"own": [("1990", "vasamuseet")]}),
        (["Fermi Gamma-ray Space Telescope NASA namesake origin of name", "birth year of the physicist the Fermi Gamma-ray Space Telescope is named for", "Fermi Gamma-ray Space Telescope NASA launch year mission history"], ["Enrico Fermi", "1901", "2008"], ".", [W + "Enrico_Fermi", W + "Fermi_Gamma-ray_Space_Telescope"], {"own": [("2008", r"nasa\.gov"), ("Fermi", r"nasa\.gov")]}),
        (["SI unit tesla namesake origin of name", "birth year of the inventor the SI unit tesla is named after", "\u00d8resund Bridge opening year official history"], ["Nikola Tesla", "1856", "2000"], ".", [W + "Nikola_Tesla", W + "%C3%98resund_Bridge"], {"own": [("2000", "oresundsbron")]}),
    ],
    "role3": [  # databases, payment, messaging and developer tools: each role's own replies must hold its facts
        each("Supabase pro plan review", r"supabase", [r"\$25", r"0\.125|0\.09"], [r"256 ?MB", r"400 ?s"], [r"AES-256", r"SOC ?2"], ["https://supabase.com/docs/guides/platform/billing-on-supabase", "https://supabase.com/pricing", "https://supabase.com/docs/guides/functions/limits", "https://supabase.com/security"]),
        each("Upstash Redis production review", r"upstash", [r"\$0\.20? per 100K", r"\$0\.25"], [r"10 ?MB", r"10,000|20,000"], [r"TLS", r"(?i)at rest"], ["https://upstash.com/docs/redis/overall/billing", "https://upstash.com/docs/redis/features/security"]),
        each("Fly.io production review", r"fly\.io", [r"\$0\.15", r"\$0\.02"], [r"(?i)concurrency"], [r"Firecracker", r"SOC ?2"], ["https://fly.io/pricing.md", "https://docs.fly.io/security/security-at-fly-io", "https://docs.fly.io/blueprints/setting-concurrency-limits"]),
        each("Firebase Firestore launch review", r"google", [r"50,000", r"20,000"], [r"1 MiB", r"(?i)270.seconds|10 MiB|18 MiB"], [r"IAM", r"(?i)security rules"], ["https://firebase.google.com/docs/firestore/pricing", "https://docs.cloud.google.com/firestore/quotas", "https://firebase.google.com/docs/firestore/security/overview", "https://firebase.google.com/docs/firestore/security/iam"]),
        each("Algolia production review", r"algolia", [r"\$0\.(?:50|60)", r"10,000"], [r"50 MB", r"(?i)10,000 indexing"], [r"SOC ?[23]", r"(?i)encrypt"], ["https://www.algolia.com/pricing", "https://www.algolia.com/doc/guides/scaling/algolia-service-limits.md", "https://www.algolia.com/policies/security-measures"]),
        each("CircleCI launch review", r"circleci", [r"30,000", r"\$15"], [r"(?i)concurren"], [r"SOC ?2", r"(?i)encrypt"], ["https://circleci.com/pricing", "https://circleci.com/security"]),
        each("Sentry purchase review", r"sentry", [r"0\.000363", r"50,000"], [r"(?i)\d+ ?(?:KB|MB|events|requests)"], [r"SOC 2", r"ISO 27001"], ["https://sentry.io/pricing", "https://sentry.io/security", "https://docs.sentry.io/pricing/quotas/manage-event-stream-guide"]),
        each("Auth0 purchase review", r"auth0", [r"\$35", r"\$150"], [r"(?i)20 seconds|RPS|requests per second"], [r"(?i)encrypt"], ["https://auth0.com/pricing.md", "https://auth0.com/docs/customize/actions/limitations", "https://auth0.com/docs/secure/data-privacy-and-compliance/gdpr"]),
        each("Neon Postgres production review", r"neon", [r"0\.106", r"0\.35"], [r"(?i)\d+ (?:GB|MB|CU|connections)"], [r"TLS", r"SOC 2"], ["https://neon.com/pricing", "https://neon.com/docs/security/security-overview", "https://neon.com/docs/introduction/plans"]),
        each("Stripe Connect launch review", r"stripe", [r"0\.25%"], [r"(?i)per second"], [r"PCI"], ["https://stripe.com/connect/pricing", "https://docs.stripe.com/rate-limits", "https://docs.stripe.com/security"]),
        each("Postmark purchase review", r"postmark", [r"\$15"], [r"(?i)10 ?MB|50 (?:messages|recipients)|\b500\b"], [r"(?i)TLS|SOC 2|encrypt"], ["https://postmarkapp.com/pricing", "https://postmarkapp.com/developer/api/email-api", "https://postmarkapp.com/developer/user-guide/send-email-with-smtp"]),
        each("PlanetScale production review", r"planetscale", [r"\$\d+"], [r"(?i)\d+ (?:GB|MB|seconds|connections)|100,000"], [r"(?i)encrypt", r"SOC 2"], ["https://planetscale.com/pricing", "https://planetscale.com/docs/security", "https://planetscale.com/docs/vitess/troubleshooting/planetscale-system-limits"]),
    ],
    "filing": [
        filing("Caterpillar", "CIK0000018230/us-gaap/Assets", "FY2021", "total assets December 31 2021", "82,793"),
        filing("Target Corporation", "CIK0000027419/us-gaap/InventoryNet", "fiscal 2020", "inventory January 30 2021", "10,653"),
        filing("Adobe", "CIK0000796343/us-gaap/Goodwill", "fiscal 2022", "goodwill December 2 2022", "12,787"),
        filing("Procter & Gamble", "CIK0000080424/us-gaap/Goodwill", "fiscal 2021", "goodwill June 30 2021", "40,924"),
        filing("Merck", "CIK0000310158/us-gaap/Assets", "2021", "total assets December 31 2021", "105,694"),
        filing("Exxon Mobil", "CIK0000034088/us-gaap/Assets", "2021", "total assets December 31 2021", "338,923"),
        filing("FedEx", "CIK0001048911/us-gaap/PropertyPlantAndEquipmentNet", "fiscal 2022", "net property and equipment May 31 2022", "38,091"),
        filing("Walt Disney", "CIK0001744489/us-gaap/Goodwill", "fiscal 2021", "goodwill October 2 2021", "78,071"),
        filing("Cisco", "CIK0000858877/us-gaap/Goodwill", "fiscal 2021", "goodwill July 31 2021", "38,168"),
        filing("PepsiCo", "CIK0000077476/us-gaap/InventoryNet", "2020", "inventories December 26 2020", "4,172"),
        filing("Lockheed Martin", "CIK0000936468/us-gaap/Assets", "2020", "total assets December 31 2020", "50,710"),
        filing("Union Pacific", "CIK0000100885/us-gaap/Assets", "2020", "total assets December 31 2020", "62,398"),
    ],
    "table": [
        (["2016 Rio Summer Olympics medal table Jamaica gold silver bronze country row"], [r"Jamaica[^\n]*\| 6 \| 3 \| 2"], "2016|olympic", [W + "2016_Summer_Olympics_medal_table"]),
        (["1988 Seoul Summer Olympics medal table Hungary country row"], [r"Hungary[^\n]*\| 11 \| 6 \| 6"], "1988|olympic", [W + "1988_Summer_Olympics_medal_table"]),
        (["2010 Vancouver Winter Olympics medal table Canada gold silver bronze"], [r"Canada[^\n]*\| 14 \| 7 \| 5"], "2010|olympic", [W + "2010_Winter_Olympics_medal_table"]),
        (["2014 Sochi Winter Olympics medal table Netherlands gold silver bronze"], [r"Netherlands[^\n]*\| 8 \| 7 \| 9"], "2014|olympic", [W + "2014_Winter_Olympics_medal_table"]),
        (["1990 United States census population by state Texas population 1990"], ["16,986,510"], "census", [W + "1990_United_States_census"]),
        (["1998 FIFA World Cup final standings Croatia goals for goals against"], [r"Croatia[^\n]*\| 11 \| 5"], "1998|fifa", [W + "1998_FIFA_World_Cup"]),
        (["1976 Montreal Summer Olympics medal table Romania gold silver bronze"], [r"Romania[^\n]*\| 4 \| 9 \| 14"], "1976|olympic", [W + "1976_Summer_Olympics_medal_table"]),
        (["chemical elements table tungsten melting point kelvin"], [r"3,?695"], "element|tungsten|melting", [W + "Tungsten"]),
        (["list of tallest buildings Merdeka 118 height metres floors"], [r"678\.9"], "tallest|merdeka", [W + "Merdeka_118"]),
        (["IANA HTTP status code registry 425 description reference"], [r"Too Early[^\n]*8470"], r"iana\.org", ["https://www.iana.org/assignments/http-status-codes/http-status-codes.xhtml"]),
        (["IANA DNS parameters resource record types CAA value"], [r"CAA[^\n]*257"], r"iana\.org", ["https://www.iana.org/assignments/dns-parameters/dns-parameters.xhtml"]),
        (["IANA protocol numbers registry SCTP decimal"], [r"132[^\n]*SCTP"], r"iana\.org", ["https://www.iana.org/assignments/protocol-numbers/protocol-numbers.xhtml"]),
        (["ISO 3166 country codes table Kazakhstan alpha-3 numeric"], [r"KAZ[^\n]*398"], "3166|iso", [W + "ISO_3166-1"]),
        (["2021 Canadian census population by province Nova Scotia population 2021"], ["969,383"], "census|statcan", [W + "2021_Canadian_census"]),
    ],
    "spec": [
        rfc(5321, "SMTP maximum text line length octets", r"1000\s+octets"),
        rfc(1035, "DNS label maximum octets and name maximum octets", r"63\s+octets", r"255\s+octets"),
        rfc(7540, "HTTP/2 initial flow control window size octets", r"65,535"),
        rfc(5280, "X.509 certificate serial number maximum octets", r"20\s+octets"),
        rfc(6238, "TOTP recommended default time step size", r"30\s+seconds"),
        rfc(7636, "PKCE code verifier minimum and maximum length characters", r"43\s+characters", r"128\s+characters"),
        rfc(2131, "DHCP T1 T2 renewal rebinding default times duration of lease", r"0\.5", r"0\.875"),
        rfc(9000, "QUIC minimum UDP datagram size client Initial packet", r"1200\s+bytes"),
        rfc(8259, "JSON text exchanged encoding between systems not part of closed ecosystem", r"MUST\s+be\s+encoded\s+using\s+UTF-8"),
        rfc(4271, "BGP suggested hold time and keepalive time default", r"90\s+seconds", r"1/3"),
        (["PEP 8 maximum line length characters docstrings comments"], ["79", "72"], r"python\.org|pep8", ["https://peps.python.org/pep-0008/"]),
        (["PEP 695 type parameter syntax Python version status"], [r"3\.12"], r"python\.org", ["https://peps.python.org/pep-0695/"]),
    ],
    "court": [
        case("Katz v. United States", 389, 347, "(1967) opinion Fourth Amendment protects", r"people,\s+not\s+places"),
        case("New York Times Co. v. Sullivan", 376, 254, "(1964) opinion public official defamation standard", r"reckless\s+disregard"),
        case("Loving v. Virginia", 388, 1, "(1967) opinion freedom to marry", r"basic\s+civil\s+rights\s+of\s+man"),
        case("Griswold v. Connecticut", 381, 479, "(1965) opinion Bill of Rights guarantees privacy", r"penumbras"),
        case("Erie Railroad Co. v. Tompkins", 304, 64, "(1938) opinion federal common law", r"no\s+federal\s+general\s+common\s+law"),
        case("Brady v. Maryland", 373, 83, "(1963) opinion suppression of evidence favorable to accused", r"material\s+either\s+to\s+guilt\s+or\s+to\s+punishment"),
        (["Brown v. Board of Education 347 U.S. 483 (1954) opinion separate educational facilities"], [r"inherently\s+unequal"], COURT, ["https://www.archives.gov/milestone-documents/brown-v-board-of-education"]),
        case("McCulloch v. Maryland", 17, 316, "(1819) opinion necessary and proper legitimate end", r"[Ll]et\s+the\s+end\s+be\s+legitimate"),
        case("Mathews v. Eldridge", 424, 319, "(1976) opinion due process three factors", r"risk\s+of\s+an\s+erroneous\s+deprivation"),
        case("Strickland v. Washington", 466, 668, "(1984) opinion ineffective assistance prejudice", r"reasonable\s+probability"),
    ],
    "newest": [
        release("Kubernetes minor version", "January 31 2025", "official kubernetes.io blog", (2024, 12, 11), (2024, 8, 13), ["https://kubernetes.io/releases/", W + "Kubernetes"]),
        release("Java SE feature release", "January 31 2025", "official Oracle OpenJDK", (2024, 9, 17), (2024, 3, 19), [W + "Java_version_history"]),
        release("TypeScript version", "January 31 2025", "official TypeScript blog", (2024, 11, 22), (2024, 9, 9), ["https://devblogs.microsoft.com/typescript/announcing-typescript-5-7/", "https://devblogs.microsoft.com/typescript/announcing-typescript-5-6/"]),
        release("Debian stable release", "January 31 2025", "official debian.org", (2023, 6, 10), (2021, 8, 14), ["https://www.debian.org/releases/", W + "Debian_version_history"]),
        release("Elixir minor version", "January 31 2025", "official elixir-lang.org blog", (2024, 12, 19), (2024, 6, 12), ["https://elixir-lang.org/blog/2024/12/19/elixir-v1-18-0-released/", "https://elixir-lang.org/blog/2024/06/12/elixir-v1-17-0-released/"]),
        release("Redis minor version", "October 31 2024", "official release notes", (2024, 7, 29), (2023, 8, 15), ["https://github.com/redis/redis/releases/tag/7.2.0", "https://endoflife.date/redis"]),
        release("Alpine Linux stable branch", "January 31 2025", "official alpinelinux.org", (2024, 12, 5), (2024, 5, 22), ["https://alpinelinux.org/releases/"]),
        release("macOS major version", "March 1 2025", "official Apple", (2024, 9, 16), (2023, 9, 26), [W + "MacOS_version_history"]),
        release("Spring Boot minor version", "January 31 2025", "official spring.io blog", (2024, 11, 21), (2024, 5, 23), ["https://endoflife.date/spring-boot"]),
        release("Kotlin feature release", "January 31 2025", "official Kotlin releases", (2024, 11, 27), (2024, 5, 21), ["https://kotlinlang.org/docs/releases.html", "https://endoflife.date/kotlin"]),
    ],
    "several": [
        (["Empire State Building opening year history", "Burj Khalifa architect who designed", "Burj Khalifa architect birth year biography"], ["1931", "Adrian Smith", "1944"], ".", [W + "Empire_State_Building", W + "Adrian_Smith_(architect)"]),
        (["James Webb Space Telescope namesake origin of name", "birth year of the NASA administrator the James Webb Space Telescope is named for", "James Webb Space Telescope launch year"], ["Webb", "1906", "2021"], ".", [W + "James_E._Webb", W + "James_Webb_Space_Telescope"]),
        (["Nobel Physics laureate explanation of the photoelectric effect prize year", "Eiffel Tower opening year exposition", "Oxford oldest college University College founded year"], ["Einstein", "1921", "1889", "1249"], ".", [W + "Albert_Einstein", W + "Eiffel_Tower", W + "University_College,_Oxford"]),
        (["Nobel Literature laureate born in Aracataca Colombia", "Nobel Literature 1982 laureate birth year", "One Hundred Years of Solitude first published year"], ["Garc", "1927", "1967"], ".", [W + "Gabriel_Garc%C3%ADa_M%C3%A1rquez", W + "One_Hundred_Years_of_Solitude"]),
        (["Mackenzie River namesake explorer", "birth year of the explorer the Mackenzie River is named after", "McGill University founded year"], ["Alexander Mackenzie", "1764", "1821"], ".", [W + "Mackenzie_River", W + "Alexander_Mackenzie_(explorer)", W + "McGill_University"]),
        (["Guggenheim Museum New York architect", "Guggenheim Museum New York opening year", "Guggenheim New York architect birth year"], ["Frank Lloyd Wright", "1959", "1867"], ".", [W + "Solomon_R._Guggenheim_Museum", W + "Frank_Lloyd_Wright"]),
        (["Nobel Physiology or Medicine laureates structure of DNA double helix 1962", "Nobel laureate DNA structure born in Chicago birth year"], ["Crick", "Wilkins", "Watson", "1928"], ".", [W + "James_Watson"]),
        (["Panama Canal opening year", "Suez Canal opening year", "Suez Canal developer French diplomat birth year"], ["1914", "1869", "Lesseps", "1805"], ".", [W + "Panama_Canal", W + "Suez_Canal", W + "Ferdinand_de_Lesseps"]),
        (["Mount Everest namesake surveyor", "birth year of the surveyor Mount Everest is named after", "first ascent of Mount Everest year"], ["George Everest", "1790", "1953"], ".", [W + "George_Everest", W + "Mount_Everest"]),
        (["Nobel Peace Prize laureate founder of the Green Belt Movement Kenya prize year", "Green Belt Movement founder birth year"], ["Maathai", "2004", "1940"], ".", [W + "Wangari_Maathai"]),
        (["Parker Solar Probe namesake astrophysicist", "birth year of the astrophysicist Parker Solar Probe is named for", "Parker Solar Probe launch year"], ["Eugene", "1927", "2018"], ".", [W + "Eugene_Parker", W + "Parker_Solar_Probe"]),
        (["Metropolitan Museum of Art founded year", "Prado Museum opening year", "Prado Museum building architect"], ["1870", "1819", "Villanueva"], ".", [W + "Metropolitan_Museum_of_Art", W + "Museo_del_Prado"]),
    ],
    "role": [
        roles("Amazon S3 launch review", r"amazon\.com|aws", r"(?i)0\.023|per GB", r"50 TB|5 TB|3,500", r"SSE-S3", ["https://aws.amazon.com/s3/pricing/", "https://docs.aws.amazon.com/AmazonS3/latest/userguide/qfacts.html", "https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html", "https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingEncryption.html"]),
        roles("Google BigQuery production review", r"google", r"1 TiB", r"100 MB|12 MB|6 hours", r"(?i)encrypt\w* [^.]{0,60}at rest|AES", ["https://cloud.google.com/bigquery/pricing", "https://cloud.google.com/bigquery/quotas", "https://cloud.google.com/bigquery/docs/encryption-at-rest"]),
        roles("Cloudflare R2 production review", r"cloudflare", r"0\.015", r"5 (?:TiB|TB)", r"(?i)AES-256|encrypted at rest", ["https://developers.cloudflare.com/r2/pricing/", "https://developers.cloudflare.com/r2/platform/limits/", "https://developers.cloudflare.com/r2/reference/data-security/"]),
        roles("MongoDB Atlas purchase review", r"mongodb", r"(?i)\$\s?\d+(?:\.\d+)?\s?/\s?(?:hour|hr|month)", r"(?i)16 (?:MB|mebibytes)|500 connections|maximum", r"(?i)SOC 2|encryption at rest|encrypted at rest", ["https://www.mongodb.com/pricing", "https://www.mongodb.com/docs/atlas/reference/atlas-limits/", "https://www.mongodb.com/docs/atlas/security-kms-encryption/"]),
        roles("Heroku production review", r"heroku|salesforce", r"\$\s?(?:5|7)\b", r"(?i)512 ?Mi?B|30.seconds?", r"(?i)SOC ?2|SOC 1", ["https://www.heroku.com/pricing", "https://devcenter.heroku.com/articles/limits", "https://www.heroku.com/compliance"]),
        roles("Amazon Kinesis Data Streams production review", r"amazon\.com|aws", r"(?i)shard hour|per GB", r"1 MB|1,000 records", r"(?i)server-side encryption|KMS", ["https://aws.amazon.com/kinesis/data-streams/pricing/", "https://docs.aws.amazon.com/streams/latest/dev/service-sizes-and-limits.html", "https://docs.aws.amazon.com/streams/latest/dev/server-side-encryption.html"]),
    ],
    "role2": [  # written later, to compare two versions on products neither had been adjusted for
        roles("Vercel pro plan review", r"vercel", r"\$20", r"800s|800 seconds|300s", r"SOC 2|AES-256", ["https://vercel.com/pricing", "https://vercel.com/docs/limits", "https://vercel.com/docs/security/compliance"]),
        roles("Amazon DynamoDB launch review", r"amazon\.com|aws", r"(?i)per GB-month|per million", r"400 KB|2,500 tables|40,000 read", r"(?i)encrypt\w*[^.]{0,40} at rest", ["https://aws.amazon.com/dynamodb/pricing/on-demand/", "https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/ServiceQuotas.html", "https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Constraints.html", "https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/EncryptionAtRest.html"]),
        roles("Amazon SQS production review", r"amazon\.com|aws", r"(?i)\$0\.40|1 million", r"(?i)14 days|12 hours|120,000", r"(?i)SSE|server-side encryption", ["https://aws.amazon.com/sqs/pricing/", "https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/quotas-messages.html", "https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-server-side-encryption.html"]),
        roles("Netlify pro plan review", r"netlify", r"\$(?:19|20)", r"(?i)\d+ (?:seconds|minutes)|1024 MB", r"SOC 2", ["https://www.netlify.com/pricing/", "https://docs.netlify.com/build/functions/overview/", "https://docs.netlify.com/build/server/limits/", "https://www.netlify.com/security/"]),
        roles("Google Pub/Sub production review", r"google", r"\$40|10 GiB", r"10 MB|1,000 messages", r"(?i)encrypt\w*[^.]{0,60}(?:at rest|keys)|customer-managed", ["https://cloud.google.com/pubsub/pricing", "https://cloud.google.com/pubsub/quotas", "https://cloud.google.com/pubsub/docs/encryption"]),
        roles("Amazon API Gateway launch review", r"amazon\.com|aws", r"\$(?:3\.50|1\.00)", r"10,000 requests per second|29 seconds|10 MB", r"(?i)IAM|WAF|TLS", ["https://aws.amazon.com/api-gateway/pricing/", "https://docs.aws.amazon.com/apigateway/latest/developerguide/limits.html", "https://docs.aws.amazon.com/apigateway/latest/developerguide/security.html"]),
        roles("Azure Functions launch review", r"microsoft|azure", r"\$0\.20|1 million|400,000", r"230 seconds|1\.5 GB|10 minutes", r"(?i)encrypt|managed identit", ["https://azure.microsoft.com/en-us/pricing/details/functions/", "https://learn.microsoft.com/en-us/azure/azure-functions/functions-scale", "https://learn.microsoft.com/en-us/azure/azure-functions/security-concepts"]),
        roles("DigitalOcean App Platform purchase review", r"digitalocean", r"\$(?:5|3)\b", r"(?i)maximum|limit", r"SOC 2|SOC 3|encrypt", ["https://www.digitalocean.com/pricing/app-platform", "https://docs.digitalocean.com/products/app-platform/details/limits/", "https://www.digitalocean.com/trust/certification-reports"]),
    ],
    "paper": [
        (["\"Adam: A Method for Stochastic Optimization\" default settings alpha beta1 beta2 epsilon"], [r"0\.001", r"0\.999"], r"1412\.6980|arxiv", ["https://arxiv.org/pdf/1412.6980"]),
        (["\"Language Models are Few-Shot Learners\" GPT-3 number of parameters largest model"], [r"175\s*(?:billion|B)"], r"2005\.14165|arxiv|neurips|nips", ["https://arxiv.org/pdf/2005.14165"]),
        (["\"Very Deep Convolutional Networks for Large-Scale Image Recognition\" number of parameters network E millions"], ["144"], r"1409\.1556|arxiv", ["https://arxiv.org/pdf/1409.1556"]),
        (["\"LoRA: Low-Rank Adaptation of Large Language Models\" reduction in trainable parameters GPT-3"], [r"10,000|0\.01%"], r"2106\.09685|arxiv|openreview", ["https://arxiv.org/pdf/2106.09685"]),
        (["\"Dropout: A Simple Way to Prevent Neural Networks from Overfitting\" MNIST test error best result dropout"], [r"0\.79|0\.94|0\.95|1\.05"], r"jmlr|srivastava|toronto", ["https://jmlr.org/papers/volume15/srivastava14a/srivastava14a.pdf"]),
        (["NIST SP 800-63B memorized secret minimum length characters subscriber chosen"], [r"(?i)(?:at\s+least|minimum of)\s+(?:8|15|eight|fifteen)"], r"nist\.gov", ["https://pages.nist.gov/800-63-3/sp800-63b.html"]),
        (["\"The Google File System\" chunk size replicas default"], [r"64\s*MB", r"three"], r"google|gfs", ["https://static.googleusercontent.com/media/research.google.com/en//archive/gfs-sosp2003.pdf"]),
        (["FIPS 197 Advanced Encryption Standard number of rounds AES-256"], [r"\b14\b"], r"nist\.gov|fips", ["https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.197-upd1.pdf"]),
    ],
    "exact2": [  # both sides of a difference, the newest edition, two releases in order, one row, a number in a paper, one rule of a standard
        (["PostgreSQL timestamp without time zone versus timestamp with time zone input handling difference"], [r"silently\s+ignore", r"converted\s+to\s+UTC"], r"postgresql", ["https://www.postgresql.org/docs/current/datatype-datetime.html"]),
        (["git merge --no-ff versus --ff-only behaviour difference"], [r"create a merge commit in all cases", r"(?i)refuse to merge"], r"git-scm|git", ["https://git-scm.com/docs/git-merge"]),
        (["Go for loop variable semantics before Go 1.22 versus Go 1.22"], [r"(?i)created once|single (?:shared )?variable|per-loop|shared", r"(?i)each iteration[^.]{0,40}new|per-iteration|new variables?"], r"go\.dev|golang", ["https://go.dev/doc/go1.22"]),
        (["CSS visibility hidden versus display none effect on layout"], [r"(?i)still (?:affects|takes up|occup)|without changing the layout|remains? in the layout", r"(?i)remove[sd]?[^.]{0,60}(?:layout|flow|document)|display: ?none[^.]{0,80}(?:no space|not take|removed)"], r"mozilla|w3", ["https://developer.mozilla.org/en-US/docs/Web/CSS/visibility"]),
        (["latest TOP500 supercomputer list number one system HPL exaflops"], [r"LineShine", r"2[.,]198"], r"top500", ["https://top500.org/lists/top500/2026/11/"]),
        (["latest Unicode version total number of characters"], [r"18\.0", r"172,808"], r"unicode\.org", ["https://www.unicode.org/versions/latest/"]),
        (["latest ICML outstanding paper awards"], [r"Flexibility Trap", r"High-accuracy sampling"], r"icml\.cc", ["https://icml.cc/virtual/2026/awards_detail"]),
        release("Ruby on Rails minor version", "January 31 2025", "official rubyonrails.org blog", (2024, 11, 7), (2024, 8, 10), ["https://rubyonrails.org/2024/11/7/rails-8-no-paas-required", "https://rubyonrails.org/2024/8/10/Rails-7-2-0-has-been-released"]),
        release("NumPy minor version", "January 31 2025", "official numpy.org news", (2024, 12, 8), (2024, 8, 18), ["https://numpy.org/news/"]),
        release("Blender version", "January 31 2025", "official blender.org", (2024, 11, 19), (2024, 7, 16), ["https://endoflife.date/blender"]),
        (["NASA planetary fact sheet metric Neptune length of day hours"], [r"(?i)length of day[^\n]*\| 16\.1"], r"nasa\.gov", ["https://nssdc.gsfc.nasa.gov/planetary/factsheet/"]),
        (["2024 Paris Summer Olympics medal table Kenya gold silver bronze"], [r"Kenya[^\n]*\| 4 \| 2 \| 5"], "2024|olympic", [W + "2024_Summer_Olympics_medal_table"]),
        (["ISO 4217 currency codes table Icelandic krona numeric code"], [r"352"], "4217|iso", [W + "ISO_4217"]),
        (["ResNet paper ensemble top-5 error ImageNet test set"], [r"3\.57"], r"1512\.03385|arxiv|cvpr|thecvf", ["https://arxiv.org/pdf/1512.03385"]),
        (["Mask R-CNN paper ResNeXt-101-FPN mask AP COCO test-dev"], [r"37\.1"], r"1703\.06870|arxiv|thecvf", ["https://arxiv.org/pdf/1703.06870"]),
        (["EfficientNet-B7 paper ImageNet top-1 accuracy and number of parameters"], [r"84\.[34]", r"66\s?M"], r"1905\.11946|arxiv|mlr\.press", ["https://arxiv.org/pdf/1905.11946"]),
        (["WCAG 2.2 success criterion target size minimum CSS pixels"], [r"24 by 24"], r"w3\.org", ["https://www.w3.org/TR/WCAG22/"]),
        rfc(6455, "WebSocket close code message too big and abnormal closure", r"1009", r"1006"),
    ],
}
