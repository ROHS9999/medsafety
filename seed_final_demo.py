"""Create a NEW fictional demo account through the running local API; never overwrite a patient.

No AI consent is granted and no external AI call is made. All strengths/doses below are
software arithmetic fixtures, NOT recommendations or clinical evidence.
"""
import argparse
import os
from datetime import date, timedelta
from urllib.parse import urlsplit

import httpx


def seed(client, email, password, child=False):
    def call(method, path, headers=None, **kwargs):
        response = client.request(method, path, headers=headers, **kwargs)
        if response.status_code >= 400:
            if path == '/signup' and response.status_code == 409:
                raise ValueError('This demo email already exists. Use a new fictional email; no existing account was changed.')
            raise ValueError(f'{method} {path} returned HTTP {response.status_code}. Stop and check the local API; no existing account was overwritten.')
        return response.json() if response.status_code != 204 else None
    call('POST','/signup',json={'email':email,'password':password})
    token=call('POST','/login',data={'username':email,'password':password})['access_token']
    headers={'Authorization':'Bearer '+token}
    today=date.today()
    call('PUT','/profile',headers,json={'full_name':'Fictional Child Example' if child else 'Alex Example (fictional)',
                                      'age':10 if child else 34,'sex':'female','blood_group':'B+','is_pregnant':False})
    if child:
        return {'email':email,'kind':'child','message':'Fictional age-10 profile only. Check the limited source-table reminder; no medicines or AI permissions were added.'}
    call('POST','/conditions',headers,json={'name':'Asthma','acuity_type':'chronic','status':'ongoing','diagnosed_date':str(today-timedelta(days=100))})
    call('POST','/allergies',headers,json={'substance':'Paracetamol','reaction':'Fictional test rash','severity':'moderate'})
    call('POST','/labs',headers,json={'test_name':'eGFR','value':58,'unit':'mL/min/1.73m2','taken_on':str(today)})
    doctor=call('POST','/doctors',headers,json={'name':'Dr Anaya Demo (fictional)','speciality':'Demo record','clinic':'Fictional university test clinic'})
    call('POST','/emergency-contacts',headers,json={'name':'Fictional Demo Contact','relation':'Demo only','phone':'0000000000'})
    call('POST','/vaccinations',headers,json={'vaccine_code':'custom','custom_name':'Tetanus vaccine (fictional record)','custom_dose':'Recorded test dose','given_on':str(today-timedelta(days=30))})
    ids=[]
    for name,salt,strength,dose,frequency in [
        ('Demo Paracetamol A','Paracetamol','250 mg/tablet','1 tablet','BD'),
        ('Demo Paracetamol B','Acetaminophen','500 mg/tablet','1 tablet','OD'),
        ('Demo antiplatelet (details unknown)','Acetylsalicylic acid',None,None,None),
        ('Demo anticoagulant (details unknown)','Warfarin',None,None,None),
    ]:
        rx=call('POST','/prescriptions',headers,data={'prescription_date':str(today),'doctor_id':str(doctor['id']),'notes':'SYNTHETIC SOFTWARE DEMO ONLY — not a real prescription'})
        m=call('POST',f"/prescriptions/{rx['id']}/medicines",headers,json={'name':name,'salt_name':salt,'strength':strength,
                 'dose':dose,'frequency':frequency,'start_date':str(today),'duration_days':5})
        ids.append(m['id'])
    # Explicit fictional patient preferences, not inferred times.
    call('PUT',f'/medicines/{ids[0]}/times',headers,json={'times':['08:00','20:00']})
    call('PUT',f'/medicines/{ids[1]}/times',headers,json={'times':['09:00']})
    report=call('GET','/safety/check',headers)
    return {'email':email,'kind':'adult','medicine_ids':ids,
            'interaction_count':len(report['interactions']),'allergy_warning_count':len(report['allergy_warnings']),
            'message':'Fictional records created. Paracetamol arithmetic is 1000 mg/day; the two unknown-dose products remain uncalculated. Interaction output depends on your loaded DDInter data. No AI consent was granted.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    parser.add_argument('--email',default='medsafety-demo@example.com')
    parser.add_argument('--child',action='store_true')
    args=parser.parse_args()
    parts=urlsplit(args.base_url)
    if parts.scheme not in ('http','https') or parts.hostname not in ('localhost','127.0.0.1','::1') or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('','/'):
        parser.error('Use only the running local API, for example http://127.0.0.1:8000.')
    if not args.email.endswith('@example.com'):
        parser.error('Use a fictional @example.com account, not a real patient email.')
    password=os.getenv('MEDSAFETY_DEMO_PASSWORD','Demo-only-ChangeMe42')
    try:
        with httpx.Client(base_url=args.base_url.rstrip('/'),timeout=30,trust_env=False) as client:
            result=seed(client,args.email,password,args.child)
        print(result['message']);print('Demo sign-in email:',result['email'])
        print('Use MEDSAFETY_DEMO_PASSWORD if you set it; otherwise use the demonstration password in DEMO_RUNBOOK.md.')
    except (httpx.HTTPError,ValueError,KeyError) as error:
        print('Demo setup did not finish:',str(error) if isinstance(error,ValueError) else 'Check that the local backend is running and try with a new fictional account.')
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
