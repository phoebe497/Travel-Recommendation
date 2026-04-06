import json
from pathlib import Path

def count_enriched():
    p = Path("d:/AI_Noodle/Travel-Recommendation/data/enriched/places_with_descriptions.json")
    if p.exists():
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        total = 0
        db_p = Path("d:/AI_Noodle/Travel-Recommendation/data/db_collections/places.json")
        if db_p.exists():
            with open(db_p, "r", encoding="utf-8") as f:
                total = len(json.load(f))
        print(f"Total Enriched Places: {len(data)} / {total}")
    else:
        print("File not found.")

if __name__ == "__main__":
    count_enriched()
