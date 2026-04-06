"""
Enrich places collection with AI-generated descriptions using Gemini API.

Usage:
    # Basic run (process all places without description)
    python scripts/enrich_descriptions.py

    # Process only a specific city
    python scripts/enrich_descriptions.py --city Shanghai

    # Force re-generate descriptions (overwrite existing)
    python scripts/enrich_descriptions.py --force

    # Use multiple API keys for rotation on rate limit
    python scripts/enrich_descriptions.py --api-keys KEY1,KEY2,KEY3

    # Custom batch size and delay
    python scripts/enrich_descriptions.py --batch-size 10 --batch-delay 65
"""

import os
import sys
import json
import time
import logging
import argparse
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional

from dotenv import load_dotenv

load_dotenv(override=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

PRICE_LABELS = {
    0: "free or no cost",
    1: "budget-friendly",
    2: "moderately priced",
    3: "upscale",
    4: "luxury",
}

STRING_TO_PRICE = {
    "PRICE_LEVEL_FREE": 0,
    "PRICE_LEVEL_INEXPENSIVE": 1,
    "PRICE_LEVEL_MODERATE": 2,
    "PRICE_LEVEL_EXPENSIVE": 3,
    "PRICE_LEVEL_VERY_EXPENSIVE": 4,
}


# ─────────────────────────────────────────────
# Prompt Builder
# ─────────────────────────────────────────────
def build_prompt(place: Dict) -> str:
    name = place.get("name", "Unknown")
    city = place.get("city", "")
    country = place.get("country", "")
    types = place.get("types", [])
    rating = float(place.get("rating", 0))
    price_level_raw = place.get("priceLevel", 0)
    avg_price = float(place.get("avg_price", 0))
    block_category = place.get("block_category", "activity")

    # Clean up types for display
    skip_types = {"point_of_interest", "establishment", "premise", "geocode"}
    types_clean = [t.replace("_", " ") for t in types if t not in skip_types][:4]
    types_str = ", ".join(types_clean) if types_clean else block_category

    # Normalize price level
    if isinstance(price_level_raw, str) and price_level_raw.startswith("PRICE_LEVEL"):
        price_level = STRING_TO_PRICE.get(price_level_raw, 2)
    else:
        try:
            price_level = int(price_level_raw)
        except (ValueError, TypeError):
            price_level = 2
    
    price_label = PRICE_LABELS.get(price_level, "moderately priced")

    location_str = f"{city}, {country}" if country else city
    price_note = f" (~${avg_price:.0f}/visit)" if avg_price > 0 else ""

    prompt = f"""You are writing concise place descriptions for a smart travel recommendation system.

Place details:
- Name: {name}
- Location: {location_str}
- Category: {types_str}
- Rating: {rating:.1f}/5
- Price: {price_label}{price_note}

Task: Write exactly 2-3 concise sentences in English describing this place for travelers.
Focus on: atmosphere, what type of traveler it suits best, and one unique characteristic.
Be specific and evocative. Avoid generic filler phrases like "a great place to visit".
Output ONLY the description text, no labels, no bullet points, no prefixes."""

    return prompt


# ─────────────────────────────────────────────
# Groq Enricher with Key Rotation
# ─────────────────────────────────────────────
class GroqEnricher:
    """
    LLM enricher using Groq API (free tier).
    Free tier limits: 6,000 RPM | 14,400 RPD per key.
    Recommended model: llama-3.1-8b-instant (fast) or llama-3.3-70b-versatile (higher quality).
    """

    def __init__(self, api_keys: List[str], model_name: str = "llama-3.1-8b-instant"):
        self.api_keys = [k.strip() for k in api_keys if k.strip()]
        if not self.api_keys:
            raise ValueError(
                "No API keys provided. "
                "Set GROQ_API_KEY in .env or pass --api-keys KEY1,KEY2"
            )
        self.current_key_index = 0
        self.model_name = model_name
        self.client = None
        self._init_client()

    def _init_client(self):
        try:
            from groq import Groq
            self._Groq = Groq
            self.client = Groq(api_key=self.api_keys[self.current_key_index])
            logger.info(
                f"Groq ready | key index={self.current_key_index} | model={self.model_name}"
            )
        except ImportError:
            logger.error("groq not installed. Run: pip install groq")
            sys.exit(1)

    def rotate_key(self) -> bool:
        if len(self.api_keys) <= 1:
            return False
        self.current_key_index = (self.current_key_index + 1) % len(self.api_keys)
        self.client = self._Groq(api_key=self.api_keys[self.current_key_index])
        logger.info(f"Rotated to API key index {self.current_key_index}")
        return True

    def generate(self, prompt: str, retries: int = 15) -> Optional[str]:
        for attempt in range(retries):
            try:
                response = self.client.chat.completions.create(
                    model=self.model_name,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=250,
                    temperature=0.75,
                )
                text = response.choices[0].message.content
                return text.strip() if text else None

            except Exception as e:
                error_str = str(e).lower()
                if "429" in error_str or "rate" in error_str or "quota" in error_str:
                    logger.warning(
                        f"Rate limit hit (attempt {attempt + 1}/{retries}). "
                        "Trying key rotation..."
                    )
                    rotated = self.rotate_key()
                    if rotated:
                        time.sleep(2)
                    else:
                        wait = 30 * (attempt + 1)
                        logger.warning(f"No more keys. Waiting {wait}s...")
                        time.sleep(wait)
                elif "invalid" in error_str or "auth" in error_str or "unauthorized" in error_str:
                    logger.error(
                        f"Invalid API key (index={self.current_key_index}). Rotating..."
                    )
                    if not self.rotate_key():
                        logger.error("All API keys invalid. Check GROQ_API_KEY in .env")
                        return None
                elif "safety" in error_str or "blocked" in error_str:
                    logger.warning("Content blocked. Skipping this place.")
                    return None
                else:
                    logger.error(f"Groq error (attempt {attempt + 1}): {e}")
                    time.sleep(2)
        return None




# ─────────────────────────────────────────────
# Checkpoint Helpers (for resume after crash)
# ─────────────────────────────────────────────
def save_checkpoint(checkpoint_file: Path, processed_ids: List[str]):
    with open(checkpoint_file, "w", encoding="utf-8") as f:
        json.dump(
            {
                "processed_ids": processed_ids,
                "count": len(processed_ids),
                "updated_at": datetime.now().isoformat(),
            },
            f,
            indent=2,
        )


def load_checkpoint(checkpoint_file: Path) -> List[str]:
    if checkpoint_file.exists():
        with open(checkpoint_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        ids = data.get("processed_ids", [])
        logger.info(
            f"Checkpoint found: {len(ids)} places already processed. "
            "Run with --force to discard checkpoint."
        )
        return ids
    return []


# ─────────────────────────────────────────────
# Main Enrichment Logic
# ─────────────────────────────────────────────
def run_enrichment(args):
    from pymongo import MongoClient, UpdateOne

    # MongoDB connection
    mongo_uri = os.getenv("MONGODB_URI")
    db_name = os.getenv("MONGODB_DATABASE", "smart_travel_rs")
    if not mongo_uri:
        logger.error("MONGODB_URI not found in .env file")
        sys.exit(1)

    logger.info(f"Connecting to MongoDB: {db_name}...")
    client = MongoClient(mongo_uri, serverSelectionTimeoutMS=10_000)
    db = client[db_name]
    places_col = db["places"]

    # Build MongoDB query
    if args.force:
        query = {}
        logger.info("Force mode: will re-generate ALL descriptions")
    else:
        query = {
            "$or": [
                {"description": {"$exists": False}},
                {"description": ""},
                {"description": None},
            ]
        }

    if args.city:
        query["city"] = args.city
        logger.info(f"City filter: {args.city}")

    # Fetch target places (only fields needed for prompt)
    projection = {
        "_id": 1, "id": 1, "name": 1, "city": 1, "country": 1,
        "types": 1, "rating": 1, "priceLevel": 1, "avg_price": 1,
        "block_category": 1,
    }
    places = list(places_col.find(query, projection))
    total = len(places)

    if total == 0:
        logger.info(
            "Nothing to process — all places already have descriptions. "
            "Use --force to re-generate."
        )
        client.close()
        return

    logger.info(f"Found {total} places to enrich")

    # Checkpoint & output paths
    enriched_dir = Path("data/enriched")
    enriched_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_file = enriched_dir / ".checkpoint.json"
    output_file = enriched_dir / "places_with_descriptions.json"

    # Load checkpoint (skip already processed places from interrupted runs)
    processed_ids = load_checkpoint(checkpoint_file) if not args.force else []
    processed_set = set(processed_ids)
    pending = [p for p in places if p.get("id", str(p["_id"])) not in processed_set]
    logger.info(f"Pending (after checkpoint): {len(pending)} places")

    # Load existing backup output (to preserve already-enriched entries)
    enriched_map: Dict[str, Dict] = {}
    if output_file.exists() and not args.force:
        with open(output_file, "r", encoding="utf-8") as f:
            existing = json.load(f)
        enriched_map = {p["id"]: p for p in existing}
        logger.info(f"Loaded {len(enriched_map)} existing entries from backup JSON")

    # Init Groq — support comma-separated keys both from --api-keys flag and .env
    if args.api_keys:
        raw_keys = args.api_keys.split(",")
    else:
        raw_keys = os.getenv("GROQ_API_KEY", "").split(",")
    enricher = GroqEnricher(api_keys=raw_keys, model_name=args.model)

    # Stats
    success_count = 0
    fail_count = 0
    bulk_ops: List[UpdateOne] = []
    batch_size = args.batch_size

    logger.info("=" * 60)
    logger.info(
        f"Starting enrichment | batch_size={batch_size} | "
        f"batch_delay={args.batch_delay}s | keys={len(raw_keys)}"
    )
    logger.info("=" * 60)

    for i, place in enumerate(pending, start=1):
        place_id_str = str(place["_id"])
        place_id = place.get("id", place_id_str)
        name = place.get("name", "Unknown")
        city = place.get("city", "")

        prompt = build_prompt(place)
        description = enricher.generate(prompt)

        if description:
            bulk_ops.append(
                UpdateOne({"_id": place["_id"]}, {"$set": {"description": description}})
            )
            enriched_map[place_id] = {
                "id": place_id,
                "name": name,
                "city": city,
                "description": description,
            }
            processed_ids.append(place_id)
            success_count += 1
            logger.info(f"[{i}/{len(pending)}] OK: {name} | {city}")
        else:
            fail_count += 1
            logger.warning(f"[{i}/{len(pending)}] FAIL: {name} | {city}")

        # Flush bulk writes at batch boundary
        if len(bulk_ops) >= batch_size:
            from pymongo.errors import AutoReconnect, PyMongoError
            
            # Retry mechanism for MongoDB bulk write
            max_db_retries = 3
            for db_attempt in range(max_db_retries):
                try:
                    places_col.bulk_write(bulk_ops, ordered=False)
                    break # Success
                except (AutoReconnect, ConnectionResetError) as e:
                    if db_attempt < max_db_retries - 1:
                        logger.warning(f"DB Connection lost. Retrying in 5s... ({db_attempt + 1}/{max_db_retries})")
                        time.sleep(5)
                        # Re-connect happens automatically on next call
                    else:
                        raise e
                except PyMongoError as e:
                    logger.error(f"Critical MongoDB error: {e}")
                    raise e

            bulk_ops = []
            save_checkpoint(checkpoint_file, processed_ids)
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(list(enriched_map.values()), f, ensure_ascii=False, indent=2)
            logger.info(
                f"Batch flushed to DB and backup. "
                f"Sleeping {args.batch_delay}s..."
            )
            time.sleep(args.batch_delay)

    # Final flush (remaining ops below last batch boundary)
    if bulk_ops:
        places_col.bulk_write(bulk_ops, ordered=False)

    save_checkpoint(checkpoint_file, processed_ids)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(list(enriched_map.values()), f, ensure_ascii=False, indent=2)

    client.close()

    logger.info("=" * 60)
    logger.info(f"DONE")
    logger.info(f"  Success  : {success_count}")
    logger.info(f"  Failed   : {fail_count}")
    logger.info(f"  Total    : {total}")
    logger.info(f"  Backup   : {output_file}")
    if fail_count > 0:
        logger.info(
            "Tip: Re-run the script to retry failed places. "
            "Successful ones are checkpointed and will be skipped."
        )
    logger.info("=" * 60)


# ─────────────────────────────────────────────
# CLI Entry Point
# ─────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="Enrich places collection with AI-generated descriptions (Gemini API)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process all places (respects checkpoint for resume)
  python scripts/enrich_descriptions.py

  # Process only one city
  python scripts/enrich_descriptions.py --city Shanghai

  # Force re-generate all (ignore checkpoint)
  python scripts/enrich_descriptions.py --force

  # Rotate between 2 API keys when rate limited
  python scripts/enrich_descriptions.py --api-keys GEMINI_KEY_1,GEMINI_KEY_2

  # Smaller batch + shorter delay (for paid tier)
  python scripts/enrich_descriptions.py --batch-size 30 --batch-delay 5
        """,
    )
    parser.add_argument(
        "--city", type=str, default=None,
        help="Only process places in this city (e.g. 'Shanghai')"
    )
    parser.add_argument(
        "--force", action="store_true",
        help="Re-generate descriptions even if they already exist (discards checkpoint)"
    )
    parser.add_argument(
        "--api-keys", type=str, default=None,
        help="Comma-separated Gemini API keys. Overrides GEMINI_API_KEY from .env"
    )
    parser.add_argument(
        "--model", type=str, default="llama-3.1-8b-instant",
        help=(
            "Groq model name (default: llama-3.1-8b-instant). "
            "Alternatives: llama-3.3-70b-versatile (higher quality, slower)."
        )
    )
    parser.add_argument(
        "--batch-size", type=int, default=100,
        help=(
            "Places per batch before sleeping (default: 100). "
            "Groq free tier allows 6000 RPM — 100 per batch is very safe."
        )
    )
    parser.add_argument(
        "--batch-delay", type=int, default=2,
        help=(
            "Seconds to sleep between batches (default: 2). "
            "Groq rate limits are generous — no need for long delays."
        )
    )
    args = parser.parse_args()
    run_enrichment(args)


if __name__ == "__main__":
    main()
