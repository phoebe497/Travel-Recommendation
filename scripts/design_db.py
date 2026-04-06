"""
Database Design & Data Import Script for Smart Travel Recommendation System
=============================================================================
Script nay doc cac file tours_final_*.json trong folder data/
va tach du lieu vao cac collection MongoDB phu hop.

Collections duoc tao:
  1. tours          - Thong tin tour goc (metadata, lich trinh, user, gia ca)
  2. places         - Tat ca dia diem (restaurant, hotel, activity, ...) duy nhat
  3. users          - Thong tin user (khach du lich) duy nhat
  4. user_preferences - So thich cua user (dia diem da chon, loai tour, ...)

Su dung:
  python scripts/design_db.py               # Xuat JSON vao folder data/db_collections/
  python scripts/design_db.py --import-db   # Xuat JSON + import vao MongoDB

Luu y:
  - Script nay co the chay lai nhieu lan ma khong bi trung lap (idempotent)
  - Khi co them file tours_final_*.json moi, chi can chay lai script
"""

import json
import os
import sys
import glob
import hashlib
import re
import logging
from typing import List, Dict, Any, Optional, Set, Tuple
from collections import defaultdict
from datetime import datetime

logging.basicConfig(level=logging.INFO, format="%(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# ============================================================================
# CONSTANTS
# ============================================================================

# Block type -> Place category mapping
BLOCK_TO_CATEGORY = {
    "breakfast": "cafe",
    "lunch": "restaurant",
    "dinner": "restaurant",
    "morning": "activity",
    "afternoon": "activity",
    "evening": "activity",
    "hotel": "hotel",
}

# Place type inference from name/description keywords
RESTAURANT_KEYWORDS = [
    "restaurant", "diner", "tavern", "bistro", "grill",
    "steakhouse", "pizzeria", "eatery", "brasserie", "trattoria",
    "cantina", "taqueria", "ramen", "sushi", "noodle",
    "barbecue", "bbq", "buffet", "food court",
]

CAFE_KEYWORDS = [
    "cafe", "coffee", "bakery", "patisserie", "tea house",
    "breakfast", "brunch", "pret a manger", "starbucks",
    "pain quotidien", "croissant",
]

HOTEL_KEYWORDS = [
    "hotel", "hostel", "inn", "resort", "suites", "lodge",
    "motel", "guest house", "airbnb", "ritz", "hilton",
    "marriott", "hyatt", "sheraton", "intercontinental",
]

TRANSPORT_KEYWORDS = [
    "airport", "station", "terminal", "port",
    "bus stop", "train station",
]


def extract_city_name(destination: str) -> str:
    """
    Extract city name from destination string.
    'New York City, United States' -> 'New York City'
    'Paris, France' -> 'Paris'
    """
    parts = destination.split(",")
    return parts[0].strip()


def extract_country(destination: str) -> str:
    """
    Extract country from destination string.
    'New York City, United States' -> 'United States'
    """
    parts = destination.split(",")
    if len(parts) >= 2:
        return parts[-1].strip()
    return ""


def generate_place_id(name: str, lat: float, lng: float) -> str:
    """
    Generate a stable unique ID for a place based on name + coordinates.
    Same place with same coords always gets same ID.
    """
    # Round coords to avoid floating point issues
    key = f"{name.strip().lower()}|{round(lat, 4)}|{round(lng, 4)}"
    return "place-" + hashlib.md5(key.encode("utf-8")).hexdigest()[:12]


def infer_place_types(
    name: str,
    block_type: str,
    activity_description: str = "",
) -> List[str]:
    """
    Infer place types from name, block_type and description.
    Returns list of type strings compatible with Google Places API format.
    """
    name_lower = name.lower()
    desc_lower = activity_description.lower()
    combined = f"{name_lower} {desc_lower}"

    types = []

    # Check transport first (airports, stations)
    if any(kw in combined for kw in TRANSPORT_KEYWORDS):
        types.append("transit_station")
        return types  # Transport hubs are not restaurants/hotels

    # Check hotel
    if block_type == "hotel" or any(kw in combined for kw in HOTEL_KEYWORDS):
        types.append("lodging")
        types.append("hotel")
        return types

    # Check restaurant
    if block_type in ("lunch", "dinner") or any(kw in combined for kw in RESTAURANT_KEYWORDS):
        types.append("restaurant")
        types.append("food")
        # Sub-types based on cuisine keywords
        cuisine_map = {
            "italian": "italian_restaurant",
            "french": "french_restaurant",
            "chinese": "chinese_restaurant",
            "japanese": "japanese_restaurant",
            "korean": "korean_restaurant",
            "thai": "thai_restaurant",
            "vietnamese": "vietnamese_restaurant",
            "indian": "indian_restaurant",
            "mexican": "mexican_restaurant",
            "seafood": "seafood_restaurant",
            "pizza": "pizza_restaurant",
            "burger": "hamburger_restaurant",
            "steak": "steak_house",
            "sushi": "japanese_restaurant",
            "ramen": "japanese_restaurant",
        }
        for keyword, cuisine_type in cuisine_map.items():
            if keyword in combined:
                types.append(cuisine_type)
                break

    # Check cafe/breakfast
    if block_type == "breakfast" or any(kw in combined for kw in CAFE_KEYWORDS):
        if "restaurant" not in types:
            types.append("cafe")
            types.append("bakery")
            types.append("food")

    # Activity types from description/name
    if block_type in ("morning", "afternoon", "evening") and not types:
        activity_map = {
            "museum": "museum",
            "gallery": "art_gallery",
            "park": "park",
            "garden": "park",
            "zoo": "zoo",
            "aquarium": "aquarium",
            "beach": "beach",
            "temple": "place_of_worship",
            "church": "place_of_worship",
            "cathedral": "place_of_worship",
            "mosque": "place_of_worship",
            "pagoda": "place_of_worship",
            "palace": "tourist_attraction",
            "castle": "tourist_attraction",
            "fortress": "tourist_attraction",
            "tower": "tourist_attraction",
            "bridge": "tourist_attraction",
            "monument": "tourist_attraction",
            "statue": "tourist_attraction",
            "memorial": "tourist_attraction",
            "market": "shopping_mall",
            "mall": "shopping_mall",
            "shopping": "shopping_mall",
            "spa": "spa",
            "night": "night_club",
            "bar": "bar",
            "pub": "bar",
            "theater": "movie_theater",
            "theatre": "movie_theater",
            "broadway": "movie_theater",
            "show": "movie_theater",
            "cruise": "tourist_attraction",
            "boat": "tourist_attraction",
            "observation": "tourist_attraction",
            "viewpoint": "tourist_attraction",
            "view": "tourist_attraction",
            "skyline": "tourist_attraction",
            "historic": "historical_landmark",
            "heritage": "historical_landmark",
            "library": "library",
            "university": "university",
        }
        matched = False
        for keyword, place_type in activity_map.items():
            if keyword in combined:
                types.append(place_type)
                matched = True
        if not matched:
            types.append("tourist_attraction")

        types.append("point_of_interest")

    # Default fallback
    if not types:
        types.append("point_of_interest")

    return list(dict.fromkeys(types))  # Remove duplicates, preserve order


def infer_price_level(estimated_price: float, block_type: str) -> str:
    """
    Map estimated_price to Google-style PRICE_LEVEL string.
    """
    if estimated_price <= 0:
        return "PRICE_LEVEL_FREE"
    if block_type == "hotel":
        if estimated_price < 100:
            return "PRICE_LEVEL_INEXPENSIVE"
        elif estimated_price < 250:
            return "PRICE_LEVEL_MODERATE"
        elif estimated_price < 500:
            return "PRICE_LEVEL_EXPENSIVE"
        else:
            return "PRICE_LEVEL_VERY_EXPENSIVE"
    else:
        if estimated_price < 15:
            return "PRICE_LEVEL_INEXPENSIVE"
        elif estimated_price < 40:
            return "PRICE_LEVEL_MODERATE"
        elif estimated_price < 80:
            return "PRICE_LEVEL_EXPENSIVE"
        else:
            return "PRICE_LEVEL_VERY_EXPENSIVE"


def build_opening_hours(block_type: str, time_range: str) -> Dict:
    """
    Build regularOpeningHours from block info.
    For simplicity, assume open all 7 days within the time range.
    """
    parts = time_range.split(" - ")
    if len(parts) != 2:
        return {}

    start_str, end_str = parts[0].strip(), parts[1].strip()

    try:
        start_h, start_m = map(int, start_str.split(":"))
        end_h, end_m = map(int, end_str.split(":"))
    except ValueError:
        return {}

    # Build periods for all 7 days (0=Sunday in Google format)
    periods = []
    for day in range(7):
        periods.append({
            "open": {"day": day, "hour": start_h, "minute": start_m},
            "close": {"day": day, "hour": end_h, "minute": end_m},
        })

    return {"periods": periods}


# ============================================================================
# EXTRACTION FUNCTIONS
# ============================================================================

def extract_places_from_tours(all_tours: List[Dict]) -> Dict[str, Dict]:
    """
    Extract unique places from all tours.
    Returns dict keyed by place_id.
    """
    places = {}

    for tour in all_tours:
        destination = tour.get("destination", "")
        city = extract_city_name(destination)
        country = extract_country(destination)

        itinerary = tour.get("processed_itinerary", [])
        for day in itinerary:
            for block in day.get("blocks", []):
                block_type = block.get("block_type", "")
                time_range = block.get("time_range", "")

                for place_data in block.get("places", []):
                    name = place_data.get("name", "").strip()
                    lat = place_data.get("lat", 0.0)
                    lng = place_data.get("lng", 0.0)

                    if not name or (lat == 0.0 and lng == 0.0):
                        continue

                    place_id = generate_place_id(name, lat, lng)

                    # Skip transport hubs (airports, stations) if already exists
                    # But still store them as they may appear in itinerary
                    estimated_price = place_data.get("estimated_price", 0)
                    activity_desc = place_data.get("activity_description", "")

                    types = infer_place_types(name, block_type, activity_desc)
                    if "transit_station" in types:
                        continue  # Skip transport hubs permanently

                    if place_id not in places:
                        price_level = infer_price_level(estimated_price, block_type)

                        # Calculate a base rating from tour's rating_score_value
                        base_rating = tour.get("rating_score_value", 4.0)
                        # Add slight variation based on estimated_price (higher price = slightly higher quality expectation)
                        rating = round(min(5.0, max(3.0, base_rating + (estimated_price / 500) * 0.5)), 1)

                        opening_hours = build_opening_hours(block_type, time_range)

                        places[place_id] = {
                            "id": place_id,
                            "displayName": {"text": name},
                            "name": name,
                            "city": city,
                            "country": country,
                            "types": types,
                            "rating": rating,
                            "userRatingCount": max(10, int(tour.get("review_count", 0)) + 50),
                            "priceLevel": price_level,
                            "avg_price": estimated_price,
                            "location": {
                                "latitude": lat,
                                "longitude": lng,
                            },
                            "regularOpeningHours": opening_hours,
                            "search_query": place_data.get("search_query", ""),
                            "source_tours": [tour.get("tour_id", "")],
                            "block_category": BLOCK_TO_CATEGORY.get(block_type, "activity"),
                        }
                    else:
                        # Place already exists - add this tour as source
                        if tour.get("tour_id", "") not in places[place_id]["source_tours"]:
                            places[place_id]["source_tours"].append(tour.get("tour_id", ""))
                        # Increase rating count (more tours = more popular)
                        places[place_id]["userRatingCount"] += 10

    return places


def extract_users_from_tours(all_tours: List[Dict]) -> Dict[str, Dict]:
    """
    Extract unique users from all tours.
    Returns dict keyed by user_id.
    """
    users = {}

    for tour in all_tours:
        tour_users = tour.get("users", [])
        for user_data in tour_users:
            user_id = user_data.get("id", "")
            if not user_id:
                continue

            if user_id not in users:
                users[user_id] = {
                    "user_id": user_id,
                    "name": user_data.get("name", ""),
                    "email": user_data.get("email", ""),
                    "phone": user_data.get("phone", ""),
                    "address": user_data.get("address", ""),
                    "type": user_data.get("type", "adult"),
                    "is_booker": user_data.get("is_booker", False),
                    "tours": [tour.get("tour_id", "")],
                    "created_at": datetime.now().isoformat(),
                }
            else:
                # User exists - add tour
                tid = tour.get("tour_id", "")
                if tid not in users[user_id]["tours"]:
                    users[user_id]["tours"].append(tid)

    return users


def extract_user_preferences(
    all_tours: List[Dict],
    places_dict: Dict[str, Dict],
) -> List[Dict]:
    """
    Extract user preferences from tours.
    Each user's selected/liked places are the places from tours they participated in.
    """
    # Build reverse lookup: user_id -> list of tours
    user_tours = defaultdict(list)
    for tour in all_tours:
        for user_data in tour.get("users", []):
            user_id = user_data.get("id", "")
            if user_id:
                user_tours[user_id].append(tour)

    preferences = []

    for user_id, tours in user_tours.items():
        for tour in tours:
            destination = tour.get("destination", "")
            city = extract_city_name(destination)

            # Collect liked places by category
            liked_restaurants = []
            liked_hotels = []
            liked_activities = []

            itinerary = tour.get("processed_itinerary", [])
            for day in itinerary:
                for block in day.get("blocks", []):
                    block_type = block.get("block_type", "")
                    for place_data in block.get("places", []):
                        name = place_data.get("name", "").strip()
                        lat = place_data.get("lat", 0.0)
                        lng = place_data.get("lng", 0.0)

                        if not name or (lat == 0.0 and lng == 0.0):
                            continue

                        place_id = generate_place_id(name, lat, lng)

                        category = BLOCK_TO_CATEGORY.get(block_type, "activity")
                        if category == "restaurant" or category == "cafe":
                            if place_id not in liked_restaurants:
                                liked_restaurants.append(place_id)
                        elif category == "hotel":
                            if place_id not in liked_hotels:
                                liked_hotels.append(place_id)
                        else:
                            if place_id not in liked_activities:
                                liked_activities.append(place_id)

            # Extract tour preferences/interests
            user_input_str = tour.get("user_input", "")
            interests = []
            tour_types = []
            budget = {}
            participants = {}
            travel_time = {}

            try:
                user_input_list = json.loads(user_input_str)
                if isinstance(user_input_list, list) and len(user_input_list) > 0:
                    input_data = user_input_list[0]
                    prefs = input_data.get("preferences", {})
                    tour_types = prefs.get("tour_types", [])
                    preferred_list = input_data.get("preferred_list", [])
                    interests = tour_types + preferred_list
                    
                    # Extract budget, participants, and travel_time
                    budget = input_data.get("budget", {})
                    participants = input_data.get("participants", {})
                    travel_time = input_data.get("travel_time", {})
            except (json.JSONDecodeError, TypeError, IndexError):
                pass

            pref_doc = {
                "user_id": user_id,
                "tour_id": tour.get("tour_id", ""),
                "city_name": city,
                "liked_restaurants": liked_restaurants,
                "liked_hotels": liked_hotels,
                "liked_activities": liked_activities,
                "disliked_restaurants": [],
                "disliked_hotels": [],
                "disliked_activities": [],
                "interests": interests,
                "tour_types": tour_types,
                "budget": budget,
                "participants": participants,
                "travel_time": travel_time,
                "created_at": datetime.now().isoformat(),
            }
            preferences.append(pref_doc)

    return preferences


def build_tours_collection(all_tours: List[Dict], places_dict: Dict[str, Dict]) -> List[Dict]:
    """
    Build cleaned tours collection with place_id references.
    """
    tours_collection = []
    seen_tour_ids = set()

    for tour in all_tours:
        tour_id = tour.get("tour_id", "")
        if not tour_id or tour_id in seen_tour_ids:
            continue
        seen_tour_ids.add(tour_id)

        destination = tour.get("destination", "")
        city = extract_city_name(destination)

        # Build processed itinerary with place IDs
        itinerary = []
        for day in tour.get("processed_itinerary", []):
            day_doc = {
                "day_number": day.get("day_number", 0),
                "day_title": day.get("day_title", ""),
                "blocks": [],
                "summary": day.get("summary", {}),
            }

            for block in day.get("blocks", []):
                block_doc = {
                    "block_type": block.get("block_type", ""),
                    "time_range": block.get("time_range", ""),
                    "places": [],
                }

                for place_data in block.get("places", []):
                    name = place_data.get("name", "").strip()
                    lat = place_data.get("lat", 0.0)
                    lng = place_data.get("lng", 0.0)
                    place_id = generate_place_id(name, lat, lng) if name else ""

                    place_ref = {
                        "place_id": place_id,
                        "name": name,
                        "activity_description": place_data.get("activity_description", ""),
                        "arrival_time": place_data.get("arrival_time", ""),
                        "departure_time": place_data.get("departure_time", ""),
                        "visit_duration_hours": place_data.get("visit_duration_hours", 0),
                        "rating": places_dict.get(place_id, {}).get("rating", 4.0),
                        "estimated_price": place_data.get("estimated_price", 0),
                        "transport_to_next": place_data.get("transport_to_next"),
                    }
                    block_doc["places"].append(place_ref)

                day_doc["blocks"].append(block_doc)

            itinerary.append(day_doc)

        # Extract participant IDs
        participants = [u.get("id", "") for u in tour.get("users", []) if u.get("id")]

        tour_doc = {
            "tour_id": tour.get("tour_id", ""),
            "title": tour.get("title", ""),
            "tour_code": tour.get("tour_code", ""),
            "destination": destination,
            "city": city,
            "country": extract_country(destination),
            "departure_location": tour.get("departure_location", ""),
            "duration": tour.get("duration", ""),
            "total_days": tour.get("total_days", 0),
            "original_price": tour.get("original_price", 0),
            "price": tour.get("price", 0),
            "discount_ratio": tour.get("discount_ratio", 0),
            "rating_score_value": tour.get("rating_score_value", 0),
            "popularity_score": tour.get("popularity_score", 0),
            "review_count": tour.get("review_count", 0),
            "view_count": tour.get("view_count", 0),
            "images": tour.get("images", []),
            "participants": participants,
            "contact": tour.get("contact", {}),
            "itinerary": itinerary,
            "overall_summary": tour.get("overall_summary", {}),
            "logic_feedback": tour.get("logic_feedback", ""),
            "created_at": datetime.now().isoformat(),
        }
        tours_collection.append(tour_doc)

    return tours_collection


# ============================================================================
# MAIN EXECUTION
# ============================================================================

def load_all_tours(data_dir: str) -> List[Dict]:
    """Load all tours from tours_final_*.json files."""
    all_tours = []
    pattern = os.path.join(data_dir, "tours_final_*.json")
    files = sorted(glob.glob(pattern))

    if not files:
        logger.error(f"No tours_final_*.json files found in {data_dir}")
        return all_tours

    for f in files:
        with open(f, encoding="utf-8") as fh:
            tours = json.load(fh)
        logger.info(f"Loaded {len(tours)} tours from {os.path.basename(f)}")
        all_tours.extend(tours)

    logger.info(f"Total: {len(all_tours)} tours loaded")
    return all_tours


def export_collections(output_dir: str, collections: Dict[str, Any]):
    """Export collections to JSON files."""
    os.makedirs(output_dir, exist_ok=True)

    for name, data in collections.items():
        filepath = os.path.join(output_dir, f"{name}.json")
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False, default=str)
        logger.info(f"Exported {name}: {len(data)} documents -> {filepath}")


def import_to_mongodb(
    uri: str,
    db_name: str,
    collections: Dict[str, List[Dict]],
) -> bool:
    """Import collections to MongoDB. Returns True on success, False on failure."""
    try:
        from pymongo import MongoClient
    except ImportError:
        logger.error("pymongo not installed. Run: pip install pymongo")
        return False

    try:
        client = MongoClient(uri, serverSelectionTimeoutMS=10000)
        # Test connection
        client.server_info()
        db = client[db_name]
        logger.info(f"Connected to MongoDB successfully. Database: {db_name}")
    except Exception as e:
        logger.error(f"Failed to connect to MongoDB: {e}")
        return False

    try:
        for name, docs in collections.items():
            if not docs:
                continue

            collection = db[name]

            # Drop existing collection to avoid duplicates
            collection.drop()
            logger.info(f"Dropped existing collection: {name}")

            # Insert
            result = collection.insert_many(docs)
            logger.info(f"Inserted {len(result.inserted_ids)} documents into {name}")

            # Create indexes
            if name == "places":
                collection.create_index("id", unique=True)
                collection.create_index("city")
                collection.create_index("types")
                collection.create_index("rating")
                logger.info(f"Created indexes for {name}")
            elif name == "tours":
                collection.create_index("tour_id", unique=True)
                collection.create_index("city")
                collection.create_index("participants")
                logger.info(f"Created indexes for {name}")
            elif name == "users":
                collection.create_index("user_id", unique=True)
                collection.create_index("email")
                logger.info(f"Created indexes for {name}")
            elif name == "user_preferences":
                collection.create_index([("user_id", 1), ("city_name", 1)])
                logger.info(f"Created indexes for {name}")

        client.close()
        logger.info("MongoDB import completed!")
        return True

    except Exception as e:
        logger.error(f"MongoDB import failed: {e}")
        client.close()
        return False


def main():
    # Paths
    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_dir = os.path.dirname(script_dir)
    data_dir = os.path.join(project_dir, "data")
    output_dir = os.path.join(data_dir, "db_collections")

    # Flags
    do_import = "--import-db" in sys.argv

    # Step 1: Load all tours
    logger.info("=" * 60)
    logger.info("STEP 1: Loading tour data files...")
    logger.info("=" * 60)
    all_tours = load_all_tours(data_dir)
    if not all_tours:
        return

    # Step 2: Extract places
    logger.info("")
    logger.info("=" * 60)
    logger.info("STEP 2: Extracting unique places...")
    logger.info("=" * 60)
    places_dict = extract_places_from_tours(all_tours)
    places_list = list(places_dict.values())
    logger.info(f"Extracted {len(places_list)} unique places")

    # Stats by category
    cat_counts = defaultdict(int)
    for p in places_list:
        cat_counts[p["block_category"]] += 1
    for cat, count in sorted(cat_counts.items()):
        logger.info(f"  {cat}: {count}")

    # Stats by city
    city_counts = defaultdict(int)
    for p in places_list:
        city_counts[p["city"]] += 1
    logger.info(f"Places across {len(city_counts)} cities:")
    for city, count in sorted(city_counts.items(), key=lambda x: -x[1])[:10]:
        logger.info(f"  {city}: {count}")

    # Step 3: Extract users
    logger.info("")
    logger.info("=" * 60)
    logger.info("STEP 3: Extracting unique users...")
    logger.info("=" * 60)
    users_dict = extract_users_from_tours(all_tours)
    users_list = list(users_dict.values())
    logger.info(f"Extracted {len(users_list)} unique users")

    # Step 4: Extract user preferences
    logger.info("")
    logger.info("=" * 60)
    logger.info("STEP 4: Extracting user preferences...")
    logger.info("=" * 60)
    user_preferences = extract_user_preferences(all_tours, places_dict)
    logger.info(f"Extracted {len(user_preferences)} user preference records")

    # Step 5: Build tours collection
    logger.info("")
    logger.info("=" * 60)
    logger.info("STEP 5: Building tours collection...")
    logger.info("=" * 60)
    tours_collection = build_tours_collection(all_tours, places_dict)
    logger.info(f"Built {len(tours_collection)} tour documents")

    # Step 6: Export to JSON
    logger.info("")
    logger.info("=" * 60)
    logger.info("STEP 6: Exporting collections to JSON files...")
    logger.info("=" * 60)

    collections = {
        "places": places_list,
        "users": users_list,
        "user_preferences": user_preferences,
        "tours": tours_collection,
    }
    export_collections(output_dir, collections)

    # Step 7: Import to MongoDB (optional)
    import_success = False
    if do_import:
        logger.info("")
        logger.info("=" * 60)
        logger.info("STEP 7: Importing to MongoDB...")
        logger.info("=" * 60)

        # Import connection info from src/config.py (single source of truth)
        sys.path.insert(0, project_dir)
        from src.config import Config

        mongo_uri = Config.MONGODB_URI
        db_name = Config.MONGODB_DATABASE

        logger.info(f"MongoDB URI: {mongo_uri[:30]}...")
        logger.info(f"Database: {db_name}")
        import_success = import_to_mongodb(mongo_uri, db_name, collections)

    # Summary
    logger.info("")
    logger.info("=" * 60)
    logger.info("SUMMARY")
    logger.info("=" * 60)
    logger.info(f"  Tours:             {len(tours_collection)}")
    logger.info(f"  Unique Places:     {len(places_list)}")
    logger.info(f"  Unique Users:      {len(users_list)}")
    logger.info(f"  User Preferences:  {len(user_preferences)}")
    logger.info(f"  Cities covered:    {len(city_counts)}")
    logger.info(f"")
    logger.info(f"  JSON files saved to: {output_dir}")
    if do_import:
        if import_success:
            logger.info(f"  [OK] Data imported to MongoDB (database: {db_name})!")
        else:
            logger.error(f"  [FAILED] MongoDB import failed! Check errors above.")
    else:
        logger.info(f"  To import to MongoDB, run:")
        logger.info(f"    python scripts/design_db.py --import-db")
    logger.info("")
    logger.info("Done!")


if __name__ == "__main__":
    main()
