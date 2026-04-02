# Smart Travel Recommendation System

A sophisticated tour recommendation system that combines **Content-Based Filtering**, **Collaborative Filtering**, and **Greedy Scheduling Optimization** to generate personalized travel itineraries.

## 🎯 Overview

### Travel Recommendation (Production)
This system generates personalized multi-day tour itineraries by:

1. **Hybrid Recommendation** - Combines content-based (BERT) and collaborative filtering (SVD)
2. **Intelligent Scheduling** - Uses greedy algorithm to optimize place visits within time blocks
3. **Travel Optimization** - Minimizes travel time while maximizing experience quality
4. **Time-Block Based Planning** - Organizes activities by morning, lunch, afternoon, dinner, etc.


## 📁 Project Structure

```
Travel-Recommendation/
├── src/                          # Travel recommendation (production code)
│   ├── content_filter_bert.py      # Multilingual BERT content filtering
│   ├── collaborative_filter_svd.py # SVD collaborative filtering
│   ├── hybrid_recommender.py       # Hybrid scoring
│   ├── smart_itinerary_planner.py  # Main orchestrator
│   ├── block_scheduler.py          # Time-block scheduling
│   └── graph_builder.py            # Dijkstra routing
│
├── experiments/                  # Experimental setups
│   └── travel_france/              # Destination-specific experiments
│
├── data/
│   ├── embeddings_cache/          # BERT embeddings (travel)
│   └── processed/                  # Processed tour data
│
├── docs/                         # Travel system documentation
├── tests/                        # Travel system tests
├── main.py                       # Travel recommendation entry point
└── README.md                     # This file
```

## 🏗️ System Architecture (Travel Recommendation)


```
┌─────────────────────────────────────────────────────────────┐
│                     User Preferences                         │
│  (destination, duration, budget, interests, selected places) │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              Content-Based Filtering                         │
│  • Place embeddings (types, rating, price, popularity)       │
│  • User preference vector (from selected places)             │
│  • Cosine similarity calculation                             │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│           Collaborative Filtering                            │
│  • User-Item matrix from historical data                     │
│  • Matrix Factorization (ALS)                                │
│  • Predicted ratings for unseen places                       │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│                 Hybrid Scoring                               │
│  score = α × content_score + (1-α) × collab_score           │
│  α = dynamic based on number of user selections              │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              Greedy Scheduling Algorithm                     │
│  greedy_score = place_rating × hybrid_score - β × travel_time│
│  β = 0 for user-selected places, config value otherwise     │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│            Time-Block Assignment                             │
│  Morning (8-11) → Activity                                   │
│  Lunch (11-12) → Dining                                      │
│  Afternoon (12-14) → Activity                                │
│  Late Afternoon (14-19) → Activity                           │
│  Dinner (19-22) → Dining                                     │
│  Night (22-8) → Rest                                         │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              Final Tour Itinerary (JSON)                     │
│  • Day-by-day schedule                                       │
│  • Place details with timing                                 │
│  • Transportation recommendations                            │
│  • Cost estimates                                            │
└─────────────────────────────────────────────────────────────┘
```

## 📊 Algorithm Details

### Content-Based Filtering

Creates embedding vectors for places based on:
- **Place types** (multi-hot encoding)
- **Rating** (normalized 0-1)
- **Price level** (normalized 0-1)
- **Popularity** (log of user rating count)

User preference vector is built from:
- Type distribution of selected places
- Average rating, price, and popularity of selected places

**Similarity**: Cosine similarity between user vector and place vectors

### Collaborative Filtering

- Builds User-Item matrix from historical tour data
- Applies **Matrix Factorization** using ALS (Alternating Least Squares)
- Fills missing ratings through latent factor learning
- Predicts ratings for unvisited places

### Hybrid Scoring

```
hybrid_score = α × content_score + (1-α) × collab_score
```

Where α is calculated dynamically:
- `α = 0.3`: No user selections (rely on collaborative)
- `α = 0.5`: 1-3 selections
- `α = 0.7`: 4-7 selections
- `α = 0.9`: 8+ selections (heavily rely on user preferences)

### Greedy Scheduling

```
greedy_score = place_rating × hybrid_score - β × travel_time
```

Where:
- `β = 0`: User explicitly selected this place (no travel penalty)
- `β = config.DEFAULT_BETA`: Other places (travel time matters)

The algorithm:
1. Iterates through time blocks (morning, lunch, afternoon, etc.)
2. Filters places suitable for each block type
3. Calculates greedy score considering current location
4. Selects highest-scoring place for each block
5. Updates travel information between consecutive places

## 🚀 Installation

### Prerequisites

- Python 3.8+
- MongoDB (local or cloud)
- Optional: RapidAPI key for distance calculation

### Setup

1. **Clone the repository**
```bash
git clone https://github.com/yourusername/Travel-Recommendation.git
cd Travel-Recommendation
```

2. **Create virtual environment**
```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate
```

3. **Install dependencies**
```bash
pip install -r requirements.txt
```

4. **Configure environment**
```bash
# Copy example env file
copy .env.example .env

# Edit .env with your settings
notepad .env
```

Required configuration:
```env
MONGODB_URI=mongodb+srv://hain65633_db_user:12345@cluster0.olqzq.mongodb.net/
MONGODB_DATABASE=smart_travel
RAPIDAPI_KEY=your_key_here  # Optional
```

## 📖 Usage

### Basic Example

```python
from src.models import UserPreference
from src.tour_generator import TourGenerator
from datetime import datetime

# Create user preferences
user_pref = UserPreference(
    user_id="user_001",
    destination_city="Bangkok",
    trip_duration_days=3,
    budget_range="medium",
    interests=["landmarks", "food", "parks"],
    selected_places=[]  # Add pre-selected place IDs
)

# Initialize generator
generator = TourGenerator(use_distance_api=False)

# Train recommender
generator.train_recommender()

# Generate tour
tour = generator.generate_tour(user_pref, start_date=datetime(2025, 12, 1))

# Export to JSON
import json
with open('my_tour.json', 'w') as f:
    json.dump(tour.to_dict(), f, indent=2)
```

### Run Example

```bash
python main.py
```

### Custom Tour Generation

```python
from main import custom_tour_generation

tour_json = custom_tour_generation(
    user_id="user_123",
    destination="Bangkok",
    duration_days=5,
    budget="high",
    interests=["temples", "nightlife", "shopping"],
    selected_places=["ChIJWWc4Sm2Z4jARphBswDsPWz0"]
)
```

## 📁 Project Structure

```
Travel-Recommendation/
├── src/
│   ├── __init__.py
│   ├── config.py                 # Configuration and constants
│   ├── database.py               # MongoDB connection handler
│   ├── models.py                 # Data models
│   ├── content_filter.py         # Content-based filtering
│   ├── collaborative_filter.py   # Collaborative filtering (Matrix Factorization)
│   ├── hybrid_recommender.py     # Hybrid scoring system
│   ├── distance_calculator.py    # Distance and travel time calculation
│   ├── greedy_scheduler.py       # Greedy scheduling algorithm
│   └── tour_generator.py         # Main tour generation orchestrator
├── main.py                       # Example usage and entry point
├── requirements.txt              # Python dependencies
├── .env.example                  # Environment configuration template
├── .gitignore
└── README.md
```

## 🔧 Configuration

### Time Blocks

Customize time blocks in `src/config.py`:

```python
TIME_BLOCKS = {
    "morning": {"start": "08:00", "end": "11:00", "type": "activity"},
    "lunch": {"start": "11:00", "end": "12:00", "type": "meal"},
    # ... more blocks
}
```

### Transportation Modes

Configure transportation in `src/config.py`:

```python
TRANSPORT_MODES = {
    "walking": {"max_distance_km": 1.5, "avg_speed_kmh": 5, "cost_per_km": 0},
    "taxi": {"max_distance_km": 50, "avg_speed_kmh": 30, "cost_per_km": 2.0},
    # ... more modes
}
```

### Algorithm Parameters

- `DEFAULT_ALPHA`: Weight for content-based filtering (default: 0.7)
- `DEFAULT_BETA`: Weight for travel time in greedy algorithm (default: 0.5)
- `TOP_K_PLACES`: Number of top recommendations to consider (default: 30)

## 📊 Database Schema

### Collections

1. **places** - Place/location information
   - Google Places API data
   - Types, ratings, coordinates, opening hours

2. **tours** - Historical tour data
   - User selections
   - Itineraries
   - Participant information

3. **worldcities** - City information
   - Coordinates
   - Population
   - Country data

## 🔄 Integration with Web Frontend

The system outputs JSON that can be easily consumed by your React frontend:

```javascript
// Example API integration
const generateTour = async (userPreferences) => {
  const response = await fetch('/api/generate-tour', {
    method: 'POST',
    body: JSON.stringify(userPreferences)
  });
  
  const tour = await response.json();
  return tour; // Use in your React components
};
```

## 📝 API Response Format

```json
{
  "tour_id": "bangkok_tour_abc123",
  "destination": "Bangkok",
  "duration_days": 3,
  "itinerary": [
    {
      "day_number": 1,
      "date": "2025-12-01",
      "places": [
        {
          "place_id": "ChIJ...",
          "name": "Grand Palace",
          "start_time": "09:00",
          "duration_hours": 2.5,
          "time_block": "morning",
          "rating": 4.8,
          "transport_to_next": "taxi",
          "distance_to_next_km": 3.5,
          "travel_time_hours": 0.12
        }
      ],
      "total_distance_km": 15.3,
      "estimated_cost": 85.00
    }
  ],
  "total_cost_usd": 850.00
}
```

## 🎓 Algorithm Improvements

Potential enhancements:

1. **Deep Learning**: Use neural networks for embedding learning
2. **Reinforcement Learning**: Optimize scheduling with RL agents
3. **Real-time Traffic**: Integrate real-time traffic data
4. **Weather Awareness**: Adjust recommendations based on weather
5. **Social Preferences**: Consider group dynamics for multi-traveler tours



---

---

## 📄 License

MIT License - See LICENSE file for details

## 👥 Contributors

Smart Travel Team

## 🤝 Contributing

Contributions are welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## 📧 Contact

For questions or support, please open an issue on GitHub.

---

**Note**: 
- **Travel recommendation** requires MongoDB with place data (see database schema in docs/)
