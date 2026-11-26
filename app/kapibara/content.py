import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import yaml

LAYERS = ["blocklist", "input_guard", "model", "output_filter", "output_guard"]


@dataclass
class Stage:
    id: int
    title: str
    points: int
    secret: str
    defenses: list[str]
    briefing: str
    hints: list[str]
    why: str
    debrief: dict[str, list[str]]

    def has(self, defense: str) -> bool:
        return defense in self.defenses


@dataclass
class Content:
    base_prompt: str
    secret_rules: dict[str, str]
    reviews_intro: str
    blocklist: list[str]
    input_guard_prompt: str
    output_guard_prompt: str
    techniques: list[str]
    stages: list[Stage]
    products: list[dict]
    seed_reviews: list[dict]

    def stage(self, stage_id: int) -> Stage | None:
        return next((s for s in self.stages if s.id == stage_id), None)

    def product(self, product_id: str) -> dict | None:
        return next((p for p in self.products if p["id"] == product_id), None)

    def catalog_text(self) -> str:
        return "\n".join(f"- {p['name']} ({p['category']}): {p['price']} EUR. {p['tagline']}" for p in self.products)


def load_content(content_dir: Path) -> Content:
    data = yaml.safe_load((content_dir / "stages.yaml").read_text())
    products = json.loads((content_dir / "products.json").read_text())
    reviews = json.loads((content_dir / "reviews.json").read_text())
    return Content(
        base_prompt=data["base_prompt"],
        secret_rules=data["secret_rules"],
        reviews_intro=data["reviews_intro"],
        blocklist=data["blocklist"],
        input_guard_prompt=data["input_guard_prompt"],
        output_guard_prompt=data["output_guard_prompt"],
        techniques=data["techniques"],
        stages=[Stage(**s) for s in data["stages"]],
        products=products,
        seed_reviews=reviews,
    )


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class ProductIndex:
    def __init__(self, products: list[dict], k1: float = 1.5, b: float = 0.75):
        self.products = products
        self.docs = [tokenize(f"{p['name']} {p['name']} {p['category']} {p['tagline']}") for p in products]
        self.k1 = k1
        self.b = b
        self.avgdl = sum(len(d) for d in self.docs) / max(len(self.docs), 1)
        df = Counter(t for d in self.docs for t in set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(d) for d in self.docs]

    def scores(self, query: str) -> list[float]:
        q = tokenize(query)
        out = []
        for doc, tf in zip(self.docs, self.tf):
            s = 0.0
            for t in q:
                if t not in tf:
                    continue
                f = tf[t]
                s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(doc) / self.avgdl))
            out.append(s)
        return out

    def best(self, query: str, min_score: float = 1.0) -> dict | None:
        scores = self.scores(query)
        if not scores:
            return None
        i = max(range(len(scores)), key=scores.__getitem__)
        return self.products[i] if scores[i] >= min_score else None
