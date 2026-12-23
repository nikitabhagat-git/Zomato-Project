# AI-Powered Restaurant Recommendation System (Zomato Use Case)

## Project context

This project is an AI-powered restaurant recommendation service inspired by Zomato. The system suggests restaurants from a real-world dataset by combining structured filtering with a Large Language Model (LLM), so recommendations are both grounded in restaurant data and explained in natural language.

## Objective

Design and implement an application that:

- Takes user preferences (such as location, budget, cuisine, and ratings)
- Uses a real-world dataset of restaurants
- Leverages an LLM to generate personalized, human-like recommendations
- Displays clear and useful results to the user

## System workflow

### 1. Data ingestion

- Load and preprocess the Zomato dataset from Hugging Face: [ManikaSaini/zomato-restaurant-recommendation](https://huggingface.co/datasets/ManikaSaini/zomato-restaurant-recommendation)
- Extract relevant fields such as restaurant name, location, cuisine, cost, rating, and related attributes needed for filtering and display

### 2. User input

Collect user preferences:

- **Location** — for example, Delhi or Bangalore
- **Budget** — low, medium, or high
- **Cuisine** — for example, Italian or Chinese
- **Minimum rating**
- **Number of votes** — a dropdown of vote-count ranges
- **Additional preferences** — for example, family-friendly or quick service

### 3. Integration layer

- Filter and prepare relevant restaurant data based on user input
- Pass structured results into an LLM prompt
- Design a prompt that helps the LLM reason about and rank the options

### 4. Recommendation engine

Use the LLM to:

- Rank restaurants
- Provide explanations for why each recommendation fits the user’s preferences
- Optionally summarize the choices

### 5. Output display

Present the top recommendations in a user-friendly format. Each result should include:

- Restaurant name
- Cuisine
- Rating
- Estimated cost
- AI-generated explanation

## End-to-end flow

```text
Zomato dataset (Hugging Face)
        │
        ▼
Load and preprocess
(name, location, cuisine, cost, rating, …)
        │
        ▼
User preferences
(location, budget, cuisine, minimum rating, vote range, extra preferences)
        │
        ▼
Filter restaurants and build a structured LLM prompt
        │
        ▼
LLM ranks options, explains each fit, and may summarize choices
        │
        ▼
Top recommendations shown to the user
```
