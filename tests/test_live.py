"""Offline contract tests of real provider adapters (no live credentials/network)."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from app.agents import live
from app.agents.demo import DEFAULT_PROFILE
from app.api.models import WorkflowCreate

PROFILE={**DEFAULT_PROFILE,"name":"Test Candidate","projects":["Built APIs in Python","Built UI in React"]}
MODEL="test-model"

def greenhouse(id_,title="Software Engineering Intern",location="India"):
    return {"id":id_,"title":title,"location":{"name":location},"absolute_url":f"https://boards.greenhouse.io/test/jobs/{id_}","content":"&lt;p&gt;Python and React. &lt;script&gt;bad()&lt;/script&gt;&lt;/p&gt;"}

def response(obj,prompt=40,total=70):
    return {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps(obj)}]}}],
            "usageMetadata":{"promptTokenCount":prompt,"totalTokenCount":total}}

def llm_settings(**overrides):
    return SimpleNamespace(gemini_api_key="test-key",gemini_model=MODEL,live_job_boards="",llm_input_usd_per_million=1.,llm_output_usd_per_million=2.,**overrides)

class LiveAgentTests(unittest.TestCase):
    def test_plan_pins_boards(self):
        sources=["greenhouse:test","lever:demo","ashby:sample","greenhouse:another"]
        result=live.live_plan({"live_config":{"boards":sources,"model":MODEL}})
        batches=[n for n in result["nodes"] if n["key"].startswith("search.")]
        self.assertCountEqual([b for n in batches for b in n["input"]["boards"]],sources)
        self.assertEqual(result["provider"],"live_ats")

    def test_greenhouse_filter_html_security(self):
        jobs=live.normalize("greenhouse:test",{"jobs":[greenhouse(1),greenhouse(2,"Senior Developer"),{**greenhouse(3),"absolute_url":"javascript:alert(1)"}]})
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]["description"],"Python and React.")
        self.assertTrue(jobs[0]["url"].startswith("https://"))

    def test_lever_ashby(self):
        lever={"id":"abc","text":"Software Intern","categories":{"location":"Bengaluru","commitment":"Intern"},"descriptionPlain":"Backend APIs and SQL","hostedUrl":"https://jobs.lever.co/sample/abc"}
        ashby={"title":"AI Intern","location":"India","employmentType":"Intern","descriptionPlain":"Python machine learning","jobUrl":"https://jobs.ashbyhq.com/sample/abc","isListed":True}
        self.assertEqual(len(live.normalize("lever:test",[lever])),1)
        self.assertEqual(len(live.normalize("ashby:test",{"jobs":[ashby,{**ashby,"isListed":False}]})),1)

    def test_partial_sources_are_reported_and_no_fixtures(self):
        job=live.normalize("greenhouse:test",{"jobs":[greenhouse(1)]})[0]
        result=live.live_merge({"profile":PROFILE,"parents":{"search.a":{"jobs":[job],"sources":[{"status":"ok","board":"greenhouse:test","count":1}]},"search.b":{"jobs":[job],"sources":[{"status":"unavailable","board":"lever:bad","count":0}]}}})
        self.assertEqual(result["unique_count"],1)
        self.assertEqual(result["provider"],"live_ats")
        self.assertEqual(len(result["sources"]),2)
        with self.assertRaises(live.ProviderRequestError):
            live.live_merge({"profile":PROFILE,"parents":{"search.a":{"jobs":[],"sources":[{"status":"unavailable"}]}}})

    def test_all_temporary_board_errors_retry(self):
        with patch.object(live,"fetch_board",return_value=([],{"board":"greenhouse:test","status":"temporary_error"})):
            with self.assertRaises(live.ProviderTemporaryError): live.live_search({"node_input":{"boards":["greenhouse:test"]}})

    def test_gemini_analysis_and_resume_factual_and_usage(self):
        jobs=live.normalize("greenhouse:test",{"jobs":[greenhouse(1)]})
        jid=jobs[0]["id"]
        judge={"judgments":[{"id":jid,"score":.9,"eligible":"unknown","paid":"unknown","matched_skill_indices":[0,2],"reason":"Relevant Python and React"}]}
        draft={"drafts":[{"id":jid,"skill_indices":[2,0],"project_indices":[1,0]}]}
        with patch.object(live,"settings",llm_settings()),patch.object(live,"request_json",side_effect=[response(judge),response(draft)]) as http:
            client=live.Gemini(MODEL)
            a=live.llm_analyze({"profile":PROFILE,"parents":{"search":{"jobs":jobs}}},client)
            r=live.llm_resumes({"profile":PROFILE,"parents":{"analysis":a}},live.Gemini(MODEL))
            self.assertEqual(r["resumes"][0]["projects"],list(reversed(PROFILE["projects"])))
            self.assertEqual(a["shortlist"][0]["paid"],"unknown")
            self.assertEqual(r["resumes"][0]["name"],PROFILE["name"])
            self.assertEqual(r["_usage"]["prompt_tokens"],40)
            self.assertAlmostEqual(r["_usage"]["estimated_cost_usd"],.0001)
            sent=http.call_args_list[0].kwargs
            self.assertNotIn(PROFILE["name"],str(sent["payload"]))
            self.assertEqual(sent["headers"],{"x-goog-api-key":"test-key"})
            ev=live.evaluate_live({"profile":PROFILE,"parents":{"search":{"sources":[{"status":"ok"}],"unique_count":1},"analysis":a,"resume":r}})
            self.assertIsNone(ev["accuracy_score"]); self.assertEqual(ev["grounded_resumes"],1);self.assertEqual(ev["completion_tokens"],60)
            self.assertFalse(ev["target_reached"])

    def test_validated_call_cache_reused_after_retry(self):
        jobs=live.normalize("greenhouse:test",{"jobs":[greenhouse(1)]})
        judge={"judgments":[{"id":jobs[0]["id"],"score":.9,"eligible":"yes","paid":"yes","matched_skill_indices":[0],"reason":"Fit"}]}
        cache={};inputs={"profile":PROFILE,"parents":{"search":{"jobs":jobs}}}
        with patch.object(live,"settings",llm_settings()),patch.object(live,"request_json",return_value=response(judge)) as http:
            a=live.llm_analyze(inputs,live.Gemini(MODEL,(cache.get,cache.__setitem__)))
            b=live.llm_analyze(inputs,live.Gemini(MODEL,(cache.get,cache.__setitem__)))
            self.assertEqual(http.call_count,1);self.assertEqual(a,b);self.assertEqual(len(cache),1)

    def test_invalid_llm_response_not_cached(self):
        jobs=live.normalize("greenhouse:test",{"jobs":[greenhouse(1)]}); cache={}
        with patch.object(live,"settings",llm_settings()),patch.object(live,"request_json",return_value=response({"judgments":[{"id":"invented"}]})):
            with self.assertRaises(live.ProviderOutputError):
                live.llm_analyze({"profile":PROFILE,"parents":{"search":{"jobs":jobs}}},live.Gemini(MODEL,(cache.get,cache.__setitem__)))
            self.assertFalse(cache)

    def test_invalid_resume_indices_rejected(self):
        jobs=live.normalize("greenhouse:test",{"jobs":[greenhouse(1)]})
        shortlist=[{**jobs[0],"matched_skills":["Python"]}]
        with patch.object(live,"settings",llm_settings()),patch.object(live,"request_json",return_value=response({"drafts":[{"id":jobs[0]["id"],"skill_indices":[999],"project_indices":[]}]})):
            with self.assertRaises(live.ProviderOutputError):live.llm_resumes({"profile":PROFILE,"parents":{"analysis":{"shortlist":shortlist}}},live.Gemini(MODEL))

    def test_empty_live_results_use_no_llm(self):
        with patch.object(live,"settings",llm_settings()),patch.object(live,"request_json") as http:
            a=live.llm_analyze({"profile":PROFILE,"parents":{"search":{"jobs":[]}}},live.Gemini(MODEL))
            r=live.llm_resumes({"profile":PROFILE,"parents":{"analysis":a}},live.Gemini(MODEL))
            self.assertEqual(r["resumes"],[]);self.assertEqual(a["_usage"]["prompt_tokens"],0);http.assert_not_called()

    def test_demo_request_compatible(self):
        self.assertEqual(WorkflowCreate().mode,"demo")
        self.assertFalse(WorkflowCreate().consent_to_llm)

if __name__=="__main__": unittest.main()
