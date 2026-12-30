import unittest
from app.agents.demo import (DEFAULT_PROFILE, FixtureProvider, plan_task, validate_plan, merge_search, analyze, generate_resumes, evaluate, BATCHES)
from app.core.util import fingerprint, retry_delay

class AgentTests(unittest.TestCase):
    def test_plan_dag(self):
        plan=plan_task({})["nodes"]
        validate_plan(plan)
        self.assertEqual(len(plan),8)
        self.assertEqual(set(next(n for n in plan if n["key"]=="search")["deps"]),set(BATCHES))
    def test_cycle_and_unknown_dependency(self):
        for nodes in ([{"key":"planner","agent":"planner","deps":["planner"]}],
                      [{"key":"planner","agent":"planner","deps":["missing"]}]):
            with self.assertRaises(ValueError): validate_plan(nodes)
    def test_fixture_pipeline(self):
        provider=FixtureProvider()
        parts={k:{"jobs":provider.fetch(*span)} for k,span in BATCHES.items()}
        search=merge_search({"parents":parts})
        self.assertEqual(search["unique_count"],100)
        analysis=analyze({"parents":{"search":search},"profile":DEFAULT_PROFILE})
        self.assertEqual(analysis["analyzed_count"],100)
        partial=[]
        result=generate_resumes({"parents":{"analysis":analysis},"profile":DEFAULT_PROFILE},on_first_draft=partial.append)
        self.assertEqual(partial,[1])
        self.assertEqual(result["generated_count"],10)
        self.assertTrue(all(set(r["skills"])<=set(DEFAULT_PROFILE["skills"]) for r in result["resumes"]))
        score=evaluate({"parents":{"search":search,"analysis":analysis,"resume":result},"profile":DEFAULT_PROFILE})
        self.assertEqual(score["sample_count"],100)
        self.assertEqual(score["grounded_resumes"],10)
        self.assertEqual(score["prompt_tokens"],0)
    def test_hash_stable_and_retry_bounds(self):
        self.assertEqual(fingerprint({"a":1,"b":2}),fingerprint({"b":2,"a":1}))
        self.assertNotEqual(fingerprint({"a":1}),fingerprint({"a":2}))
        self.assertEqual([retry_delay(i,0) for i in (1,2,3)],[2,4,8])
        self.assertLessEqual(retry_delay(100,1),60)

if __name__=="__main__": unittest.main()
