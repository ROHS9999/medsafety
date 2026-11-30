"""End-to-end API journey using the real demo seeder and synthetic records only."""
from fastapi.testclient import TestClient

import chat_routes
import main
import models
import privacy
import seed_final_demo
from database import Base, get_db
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


def test_full_synthetic_demo_api_journey(tmp_path,monkeypatch):
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine);Session=sessionmaker(bind=engine)
    def override():
        with Session() as db:yield db
    main.app.dependency_overrides[get_db]=override
    monkeypatch.setattr(main,'UPLOAD_DIR',str(tmp_path))
    chat_routes.limiter.events.clear()
    try:
        with Session() as db:
            # Exact existing DDInter pair, copied as a test fixture, not a dose reference.
            db.add(models.DrugInteraction(drug_a='acetylsalicylic acid',drug_b='warfarin',level='Major'));db.commit()
        with TestClient(main.app) as client:
            result=seed_final_demo.seed(client,'sprint-demo@example.com','Demo-only-ChangeMe42')
            assert result['interaction_count']==1 and result['allergy_warning_count']==2
            token=client.post('/login',data={'username':'sprint-demo@example.com','password':'Demo-only-ChangeMe42'}).json()['access_token']
            h={'Authorization':'Bearer '+token}
            assert client.get('/profile',headers=h).json()['full_name']=='Alex Example (fictional)'
            exposure=client.get('/safety/daily-exposure',headers=h).json()
            paracetamol=next(item for item in exposure['ingredients'] if item['ingredient']=='paracetamol')
            assert float(paracetamol['total_mg_per_day'])==1000 and paracetamol['duplicate_ingredient']
            assert exposure['status']=='partial' and exposure['threshold']['status']=='unavailable'
            doses=client.get('/doses',headers=h).json()['days'][0]['doses'];assert len(doses)==3
            body={'medicine_id':doses[0]['medicine_id'],'scheduled_date':doses[0]['scheduled_date'],'slot':doses[0]['slot']}
            assert client.post('/doses/take',headers=h,json=body).status_code==204
            assert client.get('/doses',headers=h).json()['days'][0]['taken']==1
            assert client.post('/doses/undo',headers=h,json=body).status_code==204
            assert client.get('/doses',headers=h).json()['days'][0]['taken']==0
            for path in ['/conditions','/allergies','/labs','/doctors','/vaccinations','/emergency-contacts','/prescriptions','/summary','/emergency-card','/timeline','/reminders','/vaccines','/vaccines/reminders']:
                assert client.get(path,headers=h).status_code==200,path
            assert not client.get('/chat/consent',headers=h).json()['accepted']
            answer=client.post('/chat',headers=h,json={'question':'What was my latest kidney test result?'}).json()
            assert '58 ' in answer['answer'] and answer['provider']=='local'
            # A fresh TestClient represents reload/reconnection; stored medical data and chosen times survive.
            with TestClient(main.app) as refreshed:
                assert len(refreshed.get('/doses',headers=h).json()['days'][0]['doses'])==3
            seed_final_demo.seed(client,'sprint-child@example.com','Demo-only-ChangeMe42',child=True)
            second=client.post('/login',data={'username':'sprint-child@example.com','password':'Demo-only-ChangeMe42'}).json()['access_token']
            other={'Authorization':'Bearer '+second}
            assert client.get('/medicines',headers=other).json()==[]
            assert client.get('/allergies',headers=other).json()==[]
            assert any(item['code']=='tt_10y' for item in client.get('/vaccines/reminders',headers=other).json()['due'])
            # Consent is explicit and per account; the seeder never grants external processing.
            consent=client.get('/consent',headers=h).json()
            assert client.post('/consent',headers=h,json={'accept':True,'version':consent['version']}).status_code==200
            assert client.post('/chat/consent',headers=h,json={'accept':True,'version':chat_routes.CONSENT_VERSION}).status_code==200
            assert client.delete('/consent',headers=h).status_code==204
            assert client.post('/chat',headers=h,json={'question':'What medicines am I taking?','use_ai':True}).status_code==403
            assert client.post('/me/delete',headers=h,json={'password':'wrong'}).status_code==401
    finally:
        main.app.dependency_overrides.clear();engine.dispose()
