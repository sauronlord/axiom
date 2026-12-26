"""Everyday questions with no link: python bench/ask.py [tune|test|fresh] [-v] [--new]

The answers were written down before the engine saw the questions. None come from the hackathon's tasks.
`test` was run once before any change was made because of it. A question with no answer passes only if the
engine says so. Search replies are kept in a temp folder, so a rerun costs no search credits; --new asks again.
"""
import asyncio, json, os, re, shutil, statistics, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine.search as search
from bench.sources import KEEP, remember
from engine.answer import ask
from engine.fetch import Fetcher

SETS = {"tune": [
    ("How tall is Mount Everest?", r"8,?84[89]"), ("Who wrote The God of Small Things?", r"Arundhati Roy"), ("What is the boiling point of ethanol?", r"78"),
    ("When did India become a republic?", r"(26(th)? January|January 26(th)?),? ?(of )?1950|1950"), ("What is the capital of Australia?", r"Canberra"),
    ("How much does GitHub Copilot Pro cost per month?", r"\$ ?10"), ("What is the GST rate on gold jewellery in India?", r"\b3 ?%"), ("What is the default port for PostgreSQL?", r"5432"),
    ("How many bones are in the adult human body?", r"206"), ("What is the current RBI repo rate?", r"[4-6](\.\d+)? ?(%|per cent)"),
    ("Who won the 2031 Cricket World Cup?", None), ("What is the population of the village of Quellmoor-Zandt?", None)],
"test": [
    ("How deep is the Mariana Trench?", r"10[,.]?9\d|11[,.]0\d|36,?0\d\d|35,?8\d\d"), ("Who invented the World Wide Web?", r"Berners-Lee"), ("What year did the Titanic sink?", r"1912"),
    ("How far is the Moon from Earth?", r"38[45],?\d|238,\d|239,\d"), ("What is the speed of light in metres per second?", r"299[, ]?792[, ]?458|3 ?[x×] ?10"),
    ("How long should I boil an egg for a soft yolk?", r"\b(4|5|6|7|four|five|six|seven)\b.*min"),
    ("How much does Spotify Premium Individual cost per month in India?", r"(₹|Rs\.? ?|INR ?)139"), ("How much does a US passport book cost for an adult?", r"\$ ?(130|165)"),
    ("What is the price of the Notion Plus plan per user?", r"\$ ?(8|10|12)"), ("What is the minimum age to vote in India?", r"^(?!After studying).{0,400}\b18\b"),
    ("How much liquid can I carry in hand luggage on a plane?", r"100 ?ml|100 mill?i?|3\.4"), ("What is the fee for filing an RTI application in India?", r"(₹|Rs\.? ?|rupees )\s?10|10/?-|10 rupees|ten"),
    ("How long is an Indian passport valid for adults?", r"\b(10|ten) years"), ("What is the current PPF interest rate?", r"7\.1"),
    ("How do I undo the last git commit but keep my changes?", r"reset|--soft"), ("What HTTP status code means too many requests?", r"429"),
    ("What is the default value of innodb_buffer_pool_size in MySQL?", r"(?<!chunk_size is )(134,?217,?728|128 ?M)"), ("How many requests per hour can I make to the GitHub API without authentication?", r"\b60\b"),
    ("Who was the first woman president of India?", r"Pratibha"), ("Which is the longest river in India?", r"Gang(a|es)"),
    ("When is Diwali in 2027?", r"(29|28|30)(th)? Oct|Oct(ober)? (29|28|30)"), ("How many Lok Sabha seats does Uttar Pradesh have?", r"\b80\b"),
    ("Who won the 2035 FIFA World Cup?", None), ("What is the phone number of the Blorvex Dynamics office in Pune?", None), ("How many employees does Quibbletronix Ltd have?", None)],
"fresh": [
    ("How many teeth does an adult human have?", r"\b32\b"), ("Who painted The Starry Night?", r"Van Gogh"), ("What is the melting point of iron?", r"1[, ]?53[58]|2[, ]?800"),
    ("When was the Reserve Bank of India established?", r"1935"), ("What is the height of the Statue of Unity?", r"182"), ("How long is a UK driving licence photocard valid?", r"\b(10|ten) years"),
    ("What is the maximum file size for a Gmail attachment?", r"25 ?MB"), ("What is the default port for Redis?", r"6379"), ("How much maternity leave are women entitled to in India?", r"26 weeks|twenty-six weeks"),
    ("Who is the author of Clean Code?", r"Robert C|Martin"), ("What is the entry fee for the Moon Palace Museum in Nashik?", None), ("When did the Frobnitz Bridge in Kochi open?", None)]}


W = "https://en.wikipedia.org/wiki/"
INDIA, STATES, PEOPLE, METRO, PEAKS, KOHLI, TAJ, CUP = (W + x for x in ("India", "States_and_union_territories_of_India", "List_of_countries_and_dependencies_by_population", "List_of_metro_systems",
    "List_of_highest_mountains_on_Earth", "Virat_Kohli", "Taj_Mahal", "Cricket_World_Cup"))
# Typed the way people type. The `page` sets ask about one linked page, the `casual` sets ask the web.
SETS["casual"] = [
    ("which state has the most population in india", r"Uttar Pradesh"), ("who is the prime minister of india", r"Modi"), ("largest country in the world", r"Russia"), ("how many states in india", r"\b28\b"),
    ("who is the ceo of google", r"Pichai"), ("fastest animal in the world", r"cheetah|peregrine"), ("how old is virat kohli", r"\b38\b|1988"), ("what is the currency of japan", r"\byen\b"),
    ("who won the 2022 fifa world cup", r"Argentina"), ("how many days in a leap year", r"366"), ("what is photosynthesis", r"process|convert"), ("why is the sky blue", r"scatter"),
    ("smallest planet in the solar system", r"Mercury"), ("how many players in a cricket team", r"\b(11|eleven)\b"), ("who discovered gravity", r"Newton"), ("distance from delhi to mumbai", r"1[, ]?[1-4]\d\d"),
    ("full form of upi", r"Unified Payments? Interface"), ("capital of france", r"Paris"), ("virat kohli wife name", r"Anushka"), ("boiling point of water", r"100"),
    ("tallest building in the world", r"Burj Khalifa"), ("national animal of india", r"tiger"), ("how to take a screenshot on mac", r"Shift|Command|Cmd"), ("which planet has the most moons", r"Saturn")]
SETS["page"] = [
    ("which state has the most population", r"Uttar Pradesh", STATES), ("which state is the largest by area", r"Rajasthan", STATES), ("how many states are there", r"\b28\b", STATES), ("capital of kerala", r"Thiruvananthapuram", STATES),
    ("which state has the lowest population", r"Sikkim", STATES), ("what is the capital of india", r"New Delhi", INDIA), ("what is the population of india", r"1,?[34]\d\d|1\.[34]\d* billion", INDIA), ("when did india get independence", r"1947", INDIA),
    ("what currency is used in india", r"rupee", INDIA), ("who is the president of india", r"Murmu", INDIA), ("which country has the most people", r"India|China", PEOPLE), ("population of japan", r"12[0-4],", PEOPLE),
    ("which metro has the most stations", r"New York|Shanghai|Beijing", METRO), ("what is the second highest mountain", r"K2", PEAKS), ("how tall is k2", r"8,?611", PEAKS), ("tallest mountain", r"Everest", PEAKS),
    ("when was virat kohli born", r"1988", KOHLI), ("who is his wife", r"Anushka", KOHLI), ("who built the taj mahal", r"Shah Jahan", TAJ), ("where is the taj mahal", r"Agra", TAJ), ("why was the taj mahal built", r"Mumtaz|tomb|wife", TAJ),
    ("who has won the most world cups", r"Australia", CUP), ("price of iphone 17", None, INDIA), ("how do i bake a cake", None, TAJ)]
# Held back: first run only after the fixes that `casual` and `page` led to.
SETS["casual2"] = [
    ("which country has the most population", r"India"), ("who is the president of usa", r"Trump"), ("longest river in the world", r"Nile|Amazon"), ("how many continents are there", r"\b(7|seven)\b"),
    ("who is the ceo of microsoft", r"Nadella"), ("which is the biggest ocean", r"Pacific"), ("when did world war 2 end", r"1945"), ("what is the capital of karnataka", r"Bengaluru|Bangalore"),
    ("how many bytes in a kilobyte", r"1,?0(24|00)"), ("who wrote harry potter", r"Rowling"), ("what is machine learning", r"algorithm|data|learn"), ("national bird of india", r"peacock|peafowl"),
    ("smallest state in india by area", r"Goa"), ("how many hours should an adult sleep", r"\b(7|seven)\b"), ("who won ipl 2024", r"Kolkata|KKR"), ("how to calculate percentage", r"100")]
B = W + "List_of_largest_cities"
SETS["page2"] = [
    ("which city has the biggest population", r"Tokyo|Jakarta|Dhaka", B), ("deepest ocean trench", r"Mariana", W + "Oceanic_trench"), ("how many planets are there", r"eight|\b8\b", W + "Solar_System"), ("which planet is the biggest", r"Jupiter", W + "Solar_System"),
    ("who founded apple", r"Jobs", W + "Apple_Inc."), ("when was apple founded", r"1976", W + "Apple_Inc."), ("who is the ceo", r"Cook|Ternus", W + "Apple_Inc."), ("which country has the largest area", r"Russia", W + "List_of_countries_and_dependencies_by_area"),
    ("which is the longest river", r"Nile|Amazon", W + "List_of_river_systems_by_length"), ("how long is the ganges", r"2,?[45-7]\d\d", W + "Ganges"), ("which state has the highest literacy rate", r"Kerala|Mizoram|Ladakh|Lakshadweep|Tripura", W + "Literacy_in_India"),
    ("what is the ticket price for disneyland", None, W + "Ganges")]

# Written before the fixes that casual2 and page2 led to, and first run after them.
SETS["casual3"] = [
    ("tallest mountan in india", r"Kan(g)?chen|K2"), ("who invented telephone", r"Bell"), ("what is gst", r"Goods and Services? Tax"), ("price of netflix premium in india", r"649"), ("when is republic day of india", r"26(th)?( of)? Jan|Jan\w* 26"),
    ("how many overs in a t20 match", r"\b(20|twenty)\b"), ("which country has the most olympic gold medals", r"United States|USA|\bUS\b"), ("population of mumbai", r"\d.*(million|crore|lakh)|\d,\d{3}"), ("why do we have seasons", r"tilt|axis"),
    ("how many km is a marathon", r"42"), ("what is the phone number of zentrovia cafe in indore", None), ("who won the 2040 olympics 100m final", None)]
SETS["page3"] = [
    ("how high is it", r"8,?84[89]", W + "Mount_Everest"), ("who climbed it first", r"Hillary|Tenzing", W + "Mount_Everest"), ("tallest building", r"Burj Khalifa", W + "List_of_tallest_buildings"), ("tallest building in malaysia", r"Merdeka", W + "List_of_tallest_buildings"),
    ("how many international centuries did sachin score", r"\b100\b|hundred", W + "Sachin_Tendulkar"), ("who created python", r"Rossum", W + "Python_(programming_language)"), ("when was python first released", r"1991", W + "Python_(programming_language)"),
    ("cheapest airline ticket", None, W + "Mumbai"), ("what is the population of mumbai", r"12\.\d.*million|12,\d{3}", W + "Mumbai"), ("which team has won the most titles", r"Mumbai|Chennai", W + "Indian_Premier_League"),
    ("how much does an elephant weigh", r"\d.*(kg|t\b|ton|lb)", W + "Elephant"), ("what is the wifi password", None, W + "Elephant")]

# Written before the fixes that casual3 and page3 led to, and first run after them.
SETS["casual4"] = [
    ("deepest lake in the world", r"Baikal"), ("who painted the mona lisa", r"Leonardo|Vinci"), ("how many bones in human body", r"\b206\b"), ("capital of australia", r"Canberra"), ("when was isro founded", r"1969"), ("what is inflation", r"price"),
    ("full form of isro", r"Indian Space Research"), ("who is the cheif minister of maharashtra", r"Fadnavis"), ("which state has the highest literacy rate in india", r"Kerala|Mizoram|Ladakh"), ("how many teams in ipl", r"\b(10|ten)\b"),
    ("what is the wifi password of my house", None), ("who was the first person on mars", None)]
SETS["page4"] = [
    ("how long is it", r"\d.*(km|mi)", W + "Great_Wall_of_China"), ("who built it", r"Qin|Ming", W + "Great_Wall_of_China"), ("which planet has the most moons", r"Saturn", W + "List_of_natural_satellites"), ("when did he die", r"1948", W + "Mahatma_Gandhi"),
    ("where was he born", r"Porbandar", W + "Mahatma_Gandhi"), ("what is his phone number", None, W + "Mahatma_Gandhi"), ("who is the founder", r"Tata|Jamsetji", W + "Tata_Group"), ("how many employees does it have", r"\d,\d{3}|\d lakh|million", W + "Tata_Group"),
    ("largest lake by area", r"Caspian", W + "List_of_lakes_by_area"), ("largest lake in africa", r"Victoria", W + "List_of_lakes_by_area"), ("what is the boiling point", r"\d.*°|°", W + "Water"), ("who won the 2023 world cup", None, W + "Water")]

# Written before the fixes that casual4 and page4 led to, run once at the very end.
SETS["casual5"] = [
    ("largest desert in the world", r"Antarctic|Sahara"), ("who invented the light bulb", r"Edison|Swan"), ("how many planets in the solar system", r"\b(8|eight)\b"), ("capital of canada", r"Ottawa"), ("when did india win first cricket world cup", r"1983"),
    ("what is an api", r"(?i)application programming interface|interface|set of (?:rules|protocols)"), ("population of delhi", r"\d.*(million|crore|lakh)|\d,\d{3}"), ("longest river in india", r"Gang"), ("speed of light", r"299|3 ?[x×] ?10|186"), ("what will bitcoin cost on 5 march 2031", None)]
SETS["page5"] = [
    ("what is the capital", r"Tokyo", W + "Japan"), ("how many people live there", r"12\d.*million|12\d,\d{3}", W + "Japan"), ("who discovered it", r"Fleming", W + "Penicillin"), ("largest state by population", r"California", W + "List_of_U.S._states_and_territories_by_population"),
    ("smallest state by population", r"Wyoming", W + "List_of_U.S._states_and_territories_by_population"), ("when was it built", r"188[79]", W + "Eiffel_Tower"), ("how tall is it", r"\b(330|300|312)\b", W + "Eiffel_Tower"), ("who designed it", r"Sauvestre|Eiffel|Koechlin", W + "Eiffel_Tower"),
    ("who is the ceo of tesla", None, W + "Eiffel_Tower"), ("which country has won the most world cups", r"Brazil", W + "FIFA_World_Cup")]

# The last check: written after casual5 and page5 had run, before the fixes they led to were tried on anything new.
SETS["last"] = [
    ("who is the author", r"Tolkien", W + "The_Lord_of_the_Rings"), ("when was it published", r"195[45]", W + "The_Lord_of_the_Rings"), ("what is the capital", r"Bras[ií]lia", W + "Brazil"), ("what is the population", r"21\d.*million|21\d,\d{3}", W + "Brazil"),
    ("largest country in south america", r"Brazil", W + "List_of_South_American_countries_by_area"), ("which airport is the busiest", r"Atlanta|Dubai", W + "List_of_busiest_airports_by_passenger_traffic"), ("who invented it", r"Bell", W + "Telephone"),
    ("how many moons does it have", r"\b(1|one|two|2)\b", W + "Mars"), ("how far is it from the sun", r"\d.*(km|AU|mi)", W + "Mars"), ("who won the last election", None, W + "Mars"), ("price of a ticket", None, W + "Telephone"), ("highest waterfall in the world", r"Angel|Tugela", W + "List_of_waterfalls_by_height")]


async def main(name, verbose, new):
    if new:
        shutil.rmtree(KEEP, ignore_errors=True)
    search.PROVIDERS = [remember(p) for p in search.PROVIDERS]
    fetcher, gate, rows = Fetcher(), asyncio.Semaphore(4), []

    import httpx
    from server import app
    app.state.fetcher = fetcher
    page = httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://127.0.0.1")

    async def one(query, want, url=None):
        async with gate:
            t = time.monotonic()
            if url:
                d = (await page.post("/demo/compare", json={"url": url, "query": query}, timeout=60)).json()
                took, best = time.monotonic() - t, d["found"] and not d["missing"]
                line = d["name"] or d["slice"]["line"]  # the winner of a table, when the answer is one
                ok = bool(best and re.search(want, line, re.I)) if want else not best
                rows.append((ok, took, None, bool(best)))
                return print("ok  " if ok else "MISS", f"{took:4.1f}s", query, "|", (line[:200] if best else f"(no clear answer; closest: {line[:80]})"), "|", d["slice"]["title"][:70], flush=True)
            best, sources, count = await ask(fetcher, query, lambda *a: None)
            took = time.monotonic() - t
        line = (best["name"] or best["line"]) if best else ""
        ok = bool(best and re.search(want, line, re.I)) if want else best is None
        rows.append((ok, took, count, bool(best)))
        print("ok  " if ok else "MISS", f"{took:4.1f}s", query, "|", line[:170] or "(no reliable answer)", "|", best and best["host"], f"{best['lines'][0]['cover']:.2f}" if best else "", " ".join(s["verdict"] for s in sources), flush=True)
        if verbose and not ok:
            for s in sources:
                for c in s["lines"][:2]:
                    print(f"       {c['score']:.2f} cover {c['cover']:.2f} backed {c['backed']} {s['host']} | {c['line'][:150]}")
    await asyncio.gather(*(one(*c) for c in SETS[name]))
    await fetcher.close()
    times = sorted(r[1] for r in rows)
    print(f"typical {statistics.median(times):.1f}s, slowest {times[-1]:.1f}s (four at a time)")
    print(f"{name}: {sum(r[0] for r in rows)} of {len(rows)}, wrong but shown as an answer {sum(not r[0] and r[3] for r in rows)}, no answer given though there is one {sum(not r[0] and not r[3] for r in rows)}")


if __name__ == "__main__":  # the engine starts helper processes, which import this file again
    asyncio.run(main(next((a for a in sys.argv[1:] if a in SETS), "tune"), "-v" in sys.argv, "--new" in sys.argv))
