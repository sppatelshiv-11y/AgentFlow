"""Deterministic, offline agents. No live listings or real LLM calls."""
from typing import Protocol
from app.core.config import settings
import time

DEMO_TASK = "Find 100 relevant internships, analyze job descriptions, shortlist suitable jobs, and generate tailored resumes."
DEFAULT_PROFILE = {
    "name": "Demo Candidate", "graduation_year": 2028,
    "skills": ["Python", "FastAPI", "React", "TypeScript", "SQL", "Redis", "Docker", "Node.js"],
    "projects": ["Built a FastAPI backend with asynchronous task processing.", "Developed a React dashboard using TypeScript."],
    "locations": ["Remote", "Bengaluru", "Hyderabad", "Pune", "Delhi NCR"],
}
ROLES = ("Backend Engineer Intern", "AI Engineer Intern", "Full Stack Intern", "Data Engineer Intern", "Mobile Developer Intern")
SKILLS = (("Python","FastAPI","SQL"), ("Python","Redis","Docker"), ("React","TypeScript","Node.js"), ("SQL","Python","Spark"), ("Kotlin","Android","Java"))
BATCHES = {"search.a": (0, 40), "search.b": (40, 70), "search.c": (70, 100)}

class SearchProvider(Protocol):
    def fetch(self, start: int, stop: int) -> list[dict]: ...

class FixtureProvider:
    def fetch(self, start, stop):
        jobs = []
        for i in range(start, stop):
            role_index = i % 5
            paid = i % 9 != 0
            years = [2027] if i % 11 == 0 else [2027, 2028, 2029]
            loc = ["Remote", "Bengaluru", "Hyderabad", "Pune", "Delhi NCR"][i % 5]
            # Independent reference rubric encoded in fixture labels for default profile.
            # Label mobile and data positions unsuitable, plus unpaid/ineligible roles.
            label = paid and 2028 in years and role_index in (0, 1, 2)
            jobs.append({"id": f"DEMO-{i+1:03}", "company": f"Fixture Company {i+1:03}",
                         "title": ROLES[role_index], "skills": list(SKILLS[role_index]),
                         "location": loc, "paid": paid, "eligible_years": years,
                         "description": f"Synthetic {ROLES[role_index]} position requiring {', '.join(SKILLS[role_index])}.",
                         "fixture_label": label, "source": "synthetic_fixture"})
        return jobs

def plan_task(inputs):
    nodes = [{"key":"planner","agent":"planner","deps":[],"input":{}}]
    for key, (start, stop) in BATCHES.items():
        nodes.append({"key":key,"agent":"search","deps":["planner"],"input":{"start":start,"stop":stop}})
    nodes += [
        {"key":"search","agent":"search","deps":list(BATCHES),"input":{}},
        {"key":"analysis","agent":"analysis","deps":["search"],"input":{}},
        {"key":"resume","agent":"resume","deps":["analysis"],"input":{}},
        {"key":"evaluation","agent":"evaluation","deps":["search","analysis","resume"],"input":{}},
    ]
    validate_plan(nodes)
    return {"nodes":nodes,"target_count":100,"provider":"fixture","planner":"deterministic_template"}

def validate_plan(nodes):
    if not 1 <= len(nodes) <= 40:
        raise ValueError("Invalid node count")
    by_key = {n["key"]: n for n in nodes}
    if len(by_key) != len(nodes):
        raise ValueError("Duplicate keys")
    allowed = {"planner","search","analysis","resume","evaluation"}
    visiting, visited = set(), set()
    def visit(key):
        if key in visiting:
            raise ValueError("DAG has a cycle")
        if key in visited:
            return
        if key not in by_key or by_key[key]["agent"] not in allowed:
            raise ValueError("Unknown node or agent")
        visiting.add(key)
        for dep in by_key[key]["deps"]:
            visit(dep)
        visiting.remove(key)
        visited.add(key)
    for key in by_key:
        visit(key)

def search_batch(inputs, provider: SearchProvider = FixtureProvider()):
    return {"jobs":provider.fetch(inputs["node_input"]["start"], inputs["node_input"]["stop"]), "provider":"fixture"}

def merge_search(inputs):
    unique = {}
    for parent_key in sorted(inputs["parents"]):
        for job in inputs["parents"][parent_key]["jobs"]:
            unique[job["id"]] = job
    jobs = sorted(unique.values(), key=lambda j: j["id"])
    return {"jobs":jobs,"unique_count":len(jobs),"provider":"fixture"}

def analyze(inputs):
    jobs = inputs["parents"]["search"]["jobs"]
    profile = inputs["profile"]
    skills = {s.lower() for s in profile["skills"]}
    ranked = []
    judgments = []
    for job in jobs:
        matches = sorted([s for s in job["skills"] if s.lower() in skills])
        eligible = (job["paid"] and profile["graduation_year"] in job["eligible_years"]
                    and job["location"] in profile["locations"])
        score = len(matches) / len(job["skills"])
        suitable = eligible and score >= 2/3
        judgments.append({"id":job["id"],"suitable":suitable})
        if suitable:
            ranked.append({"id":job["id"],"company":job["company"],"title":job["title"],
                           "matched_skills":matches,"score":round(score,4),"location":job["location"]})
    ranked.sort(key=lambda j:(-j["score"], j["id"]))
    return {"judgments":judgments,"suitable_count":len(ranked),"shortlist":ranked[:10],"analyzed_count":len(jobs)}

def generate_resumes(inputs, on_first_draft=None):
    profile = inputs["profile"]
    resumes = []
    for job in inputs["parents"]["analysis"]["shortlist"]:
        # Only confirmed profile fields, never claim an unverified skill or employment.
        resumes.append({"job_id":job["id"],"target_title":job["title"],"company":job["company"],
                        "name":profile["name"],"graduation_year":profile["graduation_year"],
                        "skills":job["matched_skills"],"projects":profile["projects"],
                        "summary":f"Candidate targeting {job['title']} with relevant supplied skills: {', '.join(job['matched_skills'])}."})
        if len(resumes)==1 and on_first_draft is not None:
            on_first_draft(1)  # In-memory work, BEFORE the durable node commit.
    if not resumes and on_first_draft is not None:
        on_first_draft(0)  # Also consume the one-shot fault for empty shortlists.
    return {"resumes":resumes,"generated_count":len(resumes),"method":"grounded_template"}

def evaluate(inputs):
    jobs = inputs["parents"]["search"]["jobs"]
    analysis = inputs["parents"]["analysis"]
    resumes = inputs["parents"]["resume"]["resumes"]
    predictions = {j["id"]:j["suitable"] for j in analysis["judgments"]}
    profile = inputs["profile"]
    # The fixture annotation applies to the default profile only.
    valid = profile == DEFAULT_PROFILE
    correct = sum(predictions[j["id"]] == j["fixture_label"] for j in jobs) if valid else None
    grounded = sum(set(r["skills"]).issubset(profile["skills"]) and r["projects"] == profile["projects"] for r in resumes)
    return {"accuracy_score":round(correct/len(jobs),5) if valid and jobs else None,
            "sample_count":len(jobs) if valid and jobs else None,
            "grounded_resumes":grounded,"resume_count":len(resumes),
            "accuracy_method":"synthetic default-profile labels" if valid else "unavailable for custom profile",
            "prompt_tokens":0,"completion_tokens":0,"estimated_cost_usd":0}

def compute(node_key, inputs, *, on_enter=None, on_first_draft=None, llm_cache=None):
    # The observer is called inside actual execution, not during checkpoint lookup.
    if on_enter is not None:
        on_enter()
    if inputs.get("mode")=="live":
        from app.agents.live import compute_live
        return compute_live(node_key,inputs,on_first_draft,llm_cache)
    time.sleep(settings.fixture_delay)
    if node_key in BATCHES:
        return search_batch(inputs)
    if node_key=="resume":
        return generate_resumes(inputs,on_first_draft=on_first_draft)
    return {"planner":plan_task,"search":merge_search,"analysis":analyze,
            "evaluation":evaluate}[node_key](inputs)
