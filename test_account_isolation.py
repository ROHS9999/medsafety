"""Regression: a deleted SQLite user ID must never make an old JWT valid for a new account."""
from security import create_token
from test_daily_exposure import env  # noqa: F401


def signup(client,email):
    response=client.post('/signup',json={'email':email,'password':'syntheticPassword123'})
    assert response.status_code==201
    token=client.post('/login',data={'username':email,'password':'syntheticPassword123'}).json()['access_token']
    return response.json()['id'],{'Authorization':'Bearer '+token}


def test_deleted_id_reuse_cannot_revive_old_account_token(env):
    old_id,old=signup(env.client,'deleted.synthetic@example.com')
    assert env.client.post('/me/delete',headers=old,json={'password':'syntheticPassword123'}).status_code==200
    new_id,new=signup(env.client,'new.synthetic@example.com')
    assert new_id==old_id  # Reproduce SQLite's reuse of the highest deleted integer primary key.
    assert env.client.put('/profile',headers=new,json={'full_name':'NEW ACCOUNT PRIVATE'}).status_code==200
    assert env.client.get('/me',headers=old).status_code==401
    assert env.client.get('/profile',headers=old).status_code==401
    assert env.client.post('/chat',headers=old,json={'question':'Summarise my health records.'}).status_code==401


def test_pre_upgrade_legacy_token_cannot_access_a_replacement_account(env):
    old_id,old=signup(env.client,'legacy.synthetic@example.com')
    legacy={'Authorization':'Bearer '+create_token(old_id)}
    env.client.post('/me/delete',headers=old,json={'password':'syntheticPassword123'})
    new_id,new=signup(env.client,'replacement.synthetic@example.com')
    assert old_id==new_id
    assert env.client.get('/me',headers=legacy).status_code==401
    assert env.client.get('/me',headers=new).status_code==200
