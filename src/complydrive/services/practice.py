"""Highway-practice questions written for this app, and a topic model that stays shut until it has data."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import PracticeAttempt

MIN_ANSWERS = 30

QUESTIONS: list[dict] = [
    {
        "id": "fol-1",
        "topic": "following",
        "prompt": "The car in front brakes suddenly on a dry road. What gives you room to stop?",
        "choices": ["A gap that grows with your speed", "Driving in its blind spot", "Matching its bumper"],
        "answer": 0,
    },
    {
        "id": "belt-1",
        "topic": "seatbelt",
        "prompt": "A learner is reversing inside the yard. When is the seatbelt worn?",
        "choices": ["Before the car moves", "Only on the public road", "Only on the highway"],
        "answer": 0,
    },
    {
        "id": "light-1",
        "topic": "lights",
        "prompt": "You are behind another car at night and can see its mirrors. Which lights do you use?",
        "choices": ["Dipped headlights", "Full beam", "Hazard lights the whole way"],
        "answer": 0,
    },
    {
        "id": "ped-1",
        "topic": "pedestrian",
        "prompt": "People are crossing at a zebra. What does the driver do?",
        "choices": ["Stop and wait until they have crossed", "Sound the horn and edge forward", "Pass on the shoulder"],
        "answer": 0,
    },
    {
        "id": "over-1",
        "topic": "overtaking",
        "prompt": "The car ahead is slow and the bend hides the oncoming lane. When do you overtake?",
        "choices": [
            "When you can see the road is clear to finish the pass",
            "On the bend if you are late",
            "Across a solid line",
        ],
        "answer": 0,
    },
    {
        "id": "alc-1",
        "topic": "alcohol",
        "prompt": "An instructor had a drink with lunch and still feels it. What happens to the afternoon lesson?",
        "choices": [
            "The lesson stays in the yard",
            "Windows down and a slower route",
            "The learner drives and the instructor watches",
        ],
        "answer": 0,
    },
    {
        "id": "ins-1",
        "topic": "insurance",
        "prompt": "The insurance sticker on the windscreen is out of date. May the car take a paying lesson?",
        "choices": [
            "No. Third-party cover has to be in force",
            "Yes, if the learner signs a note",
            "Yes, inside the yard gates only, then onto the road",
        ],
        "answer": 0,
    },
    {
        "id": "rw-1",
        "topic": "roadworthy",
        "prompt": "The roadworthy sticker expired last week. What is the yard decision?",
        "choices": [
            "Hold the car until a new sticker is on it",
            "One short lesson is fine",
            "Drive it to the test station with a learner at the wheel",
        ],
        "answer": 0,
    },
    {
        "id": "sig-1",
        "topic": "signals",
        "prompt": "You will turn right at the next junction. When do you signal?",
        "choices": [
            "Early enough for the driver behind to see it",
            "As the wheel turns",
            "Only if a car is already beside you",
        ],
        "answer": 0,
    },
    {
        "id": "spd-1",
        "topic": "speed",
        "prompt": "A posted limit is 50 and the road is empty. What is the lesson speed?",
        "choices": [
            "At or under the posted limit",
            "Ten over, because the road is empty",
            "Whatever the learner is comfortable with",
        ],
        "answer": 0,
    },
    {
        "id": "fol-2",
        "topic": "following",
        "prompt": "Rain starts and the road shines. What happens to the gap you leave?",
        "choices": [
            "You leave more room than on a dry road",
            "You close up so nobody cuts in",
            "You switch on hazards and keep the same gap",
        ],
        "answer": 0,
    },
    {
        "id": "belt-2",
        "topic": "seatbelt",
        "prompt": "A front-seat learner says the belt is uncomfortable. What does the instructor do?",
        "choices": [
            "The belt is worn correctly before moving off",
            "Tuck it behind the seat for this lesson",
            "Hold it with one hand",
        ],
        "answer": 0,
    },
]


def public_questions() -> list[dict]:
    return [
        {"id": item["id"], "topic": item["topic"], "prompt": item["prompt"], "choices": item["choices"]}
        for item in QUESTIONS
    ]


def _by_id() -> dict[str, dict]:
    return {item["id"]: item for item in QUESTIONS}


def grade(session: Session, *, school_id: str, learner_name: str, responses: list[dict]) -> dict:
    bank = _by_id()
    if not responses:
        raise ValueError("Answer at least one question")
    correct = 0
    marked = []
    for response in responses:
        item = bank.get(str(response.get("id", "")))
        if item is None:
            continue
        choice = int(response.get("choice", -1))
        ok = choice == item["answer"]
        correct += int(ok)
        session.add(
            PracticeAttempt(
                school_id=school_id or "public",
                learner_name=(learner_name or "Learner").strip()[:255],
                topic=item["topic"],
                correct=ok,
            )
        )
        marked.append({"id": item["id"], "topic": item["topic"], "correct": ok})
    if not marked:
        raise ValueError("None of those question ids are in this practice set")
    session.flush()
    report = mastery_report(session, school_id or "public")
    return {"answered": len(marked), "correct": correct, "items": marked, "mastery": report}


def mastery_report(session: Session, school_id: str) -> dict:
    rows = list(
        session.scalars(
            select(PracticeAttempt)
            .where(PracticeAttempt.school_id == school_id)
            .order_by(PracticeAttempt.id.desc())
            .limit(500)
        ).all()
    )
    totals: dict[str, list[int]] = {}
    for row in rows:
        bucket = totals.setdefault(row.topic, [0, 0])
        bucket[1] += 1
        bucket[0] += int(row.correct)
    empirical = [
        {
            "topic": topic,
            "correct": hits,
            "answered": count,
            "accuracy": round(hits / count, 3) if count else 0,
        }
        for topic, (hits, count) in sorted(totals.items())
    ]
    empirical.sort(key=lambda item: (item["accuracy"], -item["answered"]))
    base = {
        "school_id": school_id,
        "answers": len(rows),
        "minimum_answers": MIN_ANSWERS,
        "topics": empirical,
        "weakest": [item["topic"] for item in empirical[:3]],
    }
    if len(rows) < MIN_ANSWERS:
        base.update(
            {
                "model_open": False,
                "method": "count",
                "reason": f"{len(rows)} graded answers. The topic model opens at {MIN_ANSWERS}.",
            }
        )
        return base
    labels = [int(row.correct) for row in rows]
    if len(set(labels)) < 2:
        base.update(
            {
                "model_open": False,
                "method": "count",
                "reason": "Every stored answer has the same result, so a model would have nothing to separate.",
            }
        )
        return base
    topics = sorted({row.topic for row in rows})
    index = {topic: pos for pos, topic in enumerate(topics)}
    features = [[0.0] * len(topics) for _ in rows]
    for pos, row in enumerate(rows):
        features[pos][index[row.topic]] = 1.0
    from sklearn.linear_model import LogisticRegression

    model = LogisticRegression(max_iter=200)
    model.fit(features, labels)
    predicted = []
    for topic in topics:
        vector = [[0.0] * len(topics)]
        vector[0][index[topic]] = 1.0
        chance = float(model.predict_proba(vector)[0][list(model.classes_).index(1)])
        predicted.append({"topic": topic, "probability_correct": round(chance, 3)})
    predicted.sort(key=lambda item: item["probability_correct"])
    base.update(
        {
            "model_open": True,
            "method": "logistic_regression",
            "reason": f"Fitted on {len(rows)} answers across {len(topics)} topics.",
            "predicted": predicted,
            "weakest": [item["topic"] for item in predicted[:3]],
        }
    )
    return base
