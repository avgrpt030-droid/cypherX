"""Run separately on a trusted operator host. URLs are never accepted from portal users."""
import os,time,requests
from dotenv import load_dotenv
load_dotenv()
def main():
    url=os.environ['MONITOR_URL']; webhook=os.environ['MONITOR_WEBHOOK']; key=os.environ['MONITOR_KEY']; failures=0; reported=False
    while True:
        try: healthy=requests.get(url,timeout=5,allow_redirects=False).status_code==200
        except requests.RequestException: healthy=False
        failures=0 if healthy else failures+1
        if healthy:reported=False
        if failures>=3 and not reported:
            try:
                r=requests.post(webhook,json={'endpoint':'/health','error_message':'Three consecutive health probe failures'},headers={'X-CypherX-Secret':key},timeout=10);reported=r.ok
            except requests.RequestException:pass
        time.sleep(15)
if __name__=='__main__':main()
