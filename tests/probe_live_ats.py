"""Safe public ATS-only connectivity probe. No key, LLM, profile data, or applications."""
import sys,json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from app.agents.live import configured_boards,fetch_board,live_merge
from app.agents.demo import DEFAULT_PROFILE

def main():
    boards=configured_boards()
    with ThreadPoolExecutor(max_workers=5) as pool:
        found=list(pool.map(fetch_board,boards))
    sources=[dict(status,count=len(jobs)) for jobs,status in found]
    successes=sum(s["status"]=="ok" for s in sources)
    merged=live_merge({"profile":DEFAULT_PROFILE,"parents":{"search.a":{"jobs":[j for jobs,_ in found for j in jobs],"sources":sources}}}) if successes else {"discovered_count":0,"unique_count":0}
    report={"test_type":"actual public read-only ATS HTTP requests (no LLM)",
            "fetched_at":datetime.now(timezone.utc).isoformat(),"sources":sources,
            "successful_boards":successes,"total_boards":len(sources),
            "unique_technical_internship_postings_before_cap":merged["discovered_count"],
            "selected_for_analysis":merged["unique_count"],"note":"Unverified relevance and eligibility; inventory changes."}
    print(json.dumps(report,indent=2))
    return 0 if successes else 1
if __name__=="__main__":sys.exit(main())
