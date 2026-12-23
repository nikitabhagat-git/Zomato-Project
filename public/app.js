const ANY_LOCATION = "Any locality in Bangalore";
const ANY_CUISINE = "Any";
const VOTE_RANGE_LABELS = {
  any: "Any number of votes",
  "0_50": "0–50 votes",
  "51_200": "51–200 votes",
  "201_500": "201–500 votes",
  "501_1000": "501–1,000 votes",
  "1001_plus": "1,001 or more votes",
};
const RELAXATION_LABELS = {
  cuisine: "cuisine",
  budget: "budget",
  location: "location",
};

const form = document.getElementById("preferences");
const locationSelect = document.getElementById("location");
const cuisineSelect = document.getElementById("cuisine");
const voteRangeSelect = document.getElementById("vote-range");
const ratingInput = document.getElementById("min-rating");
const ratingValue = document.getElementById("rating-value");
const notesInput = document.getElementById("additional");
const notesCount = document.getElementById("notes-count");
const submitButton = document.getElementById("submit");
const results = document.getElementById("results");
const budgetButtons = Array.from(document.querySelectorAll(".budget-btn"));

let budget = "medium";

function fillSelect(select, values, anyLabel) {
  select.replaceChildren();
  const anyOption = document.createElement("option");
  anyOption.value = anyLabel;
  anyOption.textContent = anyLabel;
  select.append(anyOption);
  values.forEach((value) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = value;
    select.append(option);
  });
}

function inr(amount) {
  return `₹${Number(amount).toLocaleString("en-IN")}`;
}

function relaxationPhrase(relaxations) {
  const labels = (relaxations || []).map((item) => RELAXATION_LABELS[item] || item);
  if (!labels.length) return "";
  if (labels.length === 1) return labels[0];
  if (labels.length === 2) return `${labels[0]} and ${labels[1]}`;
  return `${labels.slice(0, -1).join(", ")}, and ${labels[labels.length - 1]}`;
}

function statusLine(result) {
  const count = result.matched_count;
  const noun = count === 1 ? "restaurant" : "restaurants";
  if (result.relaxations && result.relaxations.length) {
    return `Matched ${count} ${noun}. Relaxed ${relaxationPhrase(result.relaxations)}.`;
  }
  return `Matched ${count} ${noun}.`;
}

function emptyStateMessage(preference, result) {
  const location = preference.location === ANY_LOCATION ? ANY_LOCATION : preference.location;
  const cuisine = preference.cuisine === ANY_CUISINE ? ANY_CUISINE : preference.cuisine;
  const tried = [
    `location ${location}`,
    `budget ${preference.budget}`,
    `cuisine ${cuisine}`,
    `minimum rating ${Number(preference.min_rating).toFixed(1)}`,
    `vote range ${VOTE_RANGE_LABELS[preference.vote_range] || preference.vote_range}`,
  ];
  if (result.relaxations && result.relaxations.length) {
    tried.push(`relaxations ${relaxationPhrase(result.relaxations)}`);
  }
  return (
    "No restaurants matched after trying " +
    tried.join("; ") +
    ". Lower the minimum rating, pick another cuisine, or choose a wider vote range."
  );
}

function banner(message, kind) {
  const wrap = document.createElement("div");
  wrap.className = `bp-banner bp-banner-${kind}`;
  wrap.setAttribute("role", "status");
  const text = document.createElement("p");
  text.textContent = message;
  wrap.append(text);
  return wrap;
}

function renderIdle() {
  results.replaceChildren();
  const idle = document.createElement("div");
  idle.className = "bp-idle";
  idle.innerHTML = `
    <p class="bp-eyebrow">Ready when you are</p>
    <h2>Five restaurants, ranked for your table</h2>
    <p>Set location, budget, cuisine, rating, and votes, then press Recommend.</p>
  `;
  results.append(idle);
}

function renderCard(card) {
  const article = document.createElement("article");
  article.className = "bp-card";

  const head = document.createElement("div");
  head.className = "bp-card-head";
  const rank = document.createElement("span");
  rank.className = "bp-rank";
  rank.textContent = String(card.rank);
  const titleWrap = document.createElement("div");
  const title = document.createElement("h2");
  title.textContent = card.name;
  const cuisine = document.createElement("p");
  cuisine.className = "bp-cuisine";
  cuisine.textContent = card.cuisines || "Cuisine not listed";
  titleWrap.append(title, cuisine);
  head.append(rank, titleWrap);

  const meta = document.createElement("div");
  meta.className = "bp-meta";
  const rating = document.createElement("span");
  rating.className = "bp-chip bp-chip-rating";
  rating.textContent = `${Number(card.rating).toFixed(1)} · ${Number(card.votes).toLocaleString("en-IN")} votes`;
  const cost = document.createElement("span");
  cost.className = "bp-chip";
  cost.textContent = `Estimated cost for two: ${inr(card.cost_for_two)}`;
  const locality = document.createElement("span");
  locality.className = "bp-chip";
  locality.textContent = card.location || "Locality not listed";
  meta.append(rating, cost, locality);

  const explanation = document.createElement("p");
  explanation.className = "bp-explain";
  explanation.textContent = card.explanation || "";

  article.append(head, meta, explanation);
  return article;
}

function renderResult(preference, result) {
  results.replaceChildren();
  if (!result.cards || !result.cards.length) {
    results.append(banner(emptyStateMessage(preference, result), "empty"));
    return;
  }

  const summary = document.createElement("div");
  summary.className = "bp-summary";
  const status = document.createElement("p");
  status.className = "bp-status";
  status.textContent = statusLine(result);
  summary.append(status);
  if (result.summary && result.summary.trim()) {
    const copy = document.createElement("p");
    copy.className = "bp-summary-copy";
    copy.textContent = result.summary.trim();
    summary.append(copy);
  }
  results.append(summary);

  if (result.api_key_missing) {
    results.append(banner("Explanations need LLM_API_KEY.", "warning"));
  }

  result.cards.forEach((card) => results.append(renderCard(card)));
}

async function loadVocabularies() {
  const response = await fetch("/api/vocabularies");
  if (!response.ok) {
    throw new Error("Could not load locality and cuisine lists.");
  }
  const payload = await response.json();
  fillSelect(locationSelect, payload.locations || [], ANY_LOCATION);
  fillSelect(cuisineSelect, payload.cuisines || [], ANY_CUISINE);
}

budgetButtons.forEach((button) => {
  button.addEventListener("click", () => {
    budget = button.dataset.budget;
    budgetButtons.forEach((item) => {
      const active = item === button;
      item.classList.toggle("is-active", active);
      item.setAttribute("aria-pressed", active ? "true" : "false");
    });
  });
});

ratingInput.addEventListener("input", () => {
  ratingValue.textContent = Number(ratingInput.value).toFixed(1);
});

notesInput.addEventListener("input", () => {
  notesCount.textContent = `${notesInput.value.length} / 500`;
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const preference = {
    location: locationSelect.value,
    budget,
    cuisine: cuisineSelect.value,
    min_rating: Number(ratingInput.value),
    vote_range: voteRangeSelect.value,
    additional_preferences: notesInput.value,
  };

  submitButton.disabled = true;
  submitButton.textContent = "Finding restaurants…";
  try {
    const response = await fetch("/api/recommend", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(preference),
    });
    const payload = await response.json();
    if (!response.ok) {
      const detail = typeof payload.detail === "string" ? payload.detail : "Could not rank restaurants.";
      results.replaceChildren(banner(detail, "error"));
      return;
    }
    renderResult(preference, payload);
  } catch (error) {
    results.replaceChildren(banner("Could not reach the recommendation service.", "error"));
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Recommend";
  }
});

loadVocabularies().catch((error) => {
  results.replaceChildren(banner(error.message, "error"));
});

renderIdle();
