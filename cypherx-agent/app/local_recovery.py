"""Opt-in local demo recovery; never executes arbitrary code or edits repositories."""
from urllib.parse import urlparse
import requests
from .config import WEBHOOK_SECRET, TARGET_CHECKOUT_URL

def recover(incident_id, event, update):
    if event.get('endpoint') != '/checkout' or event.get('error_message') != 'RuntimeError: Injected checkout failure':
        update(incident_id, 'awaiting_operator', deploy_result='Unknown failure; no automatic action taken')
        return
    url = urlparse(TARGET_CHECKOUT_URL)
    if url.scheme != 'http' or url.hostname not in ('127.0.0.1', 'localhost') or url.path != '/checkout':
        raise RuntimeError('Local demo requires a loopback checkout URL')
    base = f'{url.scheme}://{url.netloc}'
    update(incident_id, 'local_recovering', root_cause='Injected checkout bug mode')
    response = requests.post(base+'/admin/bug-mode/off', headers={'X-CypherX-Secret':WEBHOOK_SECRET}, timeout=5, allow_redirects=False)
    response.raise_for_status()
    check = requests.post(TARGET_CHECKOUT_URL, json={'cart_id':'recovery-probe'}, timeout=5, allow_redirects=False)
    check.raise_for_status()
    if check.json().get('status') != 'success':
        raise RuntimeError('Checkout verification failed')
    update(incident_id, 'recovered', deploy_result='Local bug mode disabled; checkout verified. No source patch or deployment.')
