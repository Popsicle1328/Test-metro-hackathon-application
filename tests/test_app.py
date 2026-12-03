import importlib
import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path / "test.db"}')
    monkeypatch.setenv('SECRET_KEY', 'test-only-secret-key-at-least-32-chars')
    monkeypatch.setenv('SOCIETY_INVITE_CODE', 'SECRET-INTERNAL')
    monkeypatch.setenv('SEED_DEMO', 'false')
    monkeypatch.setenv('APP_ENV', 'development')
    import app.main as module
    importlib.reload(module)
    with TestClient(module.app) as c:
        yield c

def register(c, email, name):
    r = c.post('/api/auth/register', json={
        'name': name, 'flat': 'A-100', 'email': email,
        'password': 'strongpassword11', 'invite_code': 'SECRET-INTERNAL'
    })
    assert r.status_code == 201, r.text
    return r.json()

def create(c):
    return c.post('/api/items', json={
        'title':'Cordless drill', 'category':'Hardware & DIY Tools',
        'price':50, 'unit':'day', 'description':'Works well'
    })

def test_health_and_categories(client):
    assert client.get('/api/health').json()['ok']
    assert len(client.get('/api/config').json()['categories']) == 18
    assert client.get('/api/items').status_code == 401

def test_registration_and_login(client):
    payload={'name':'User One','flat':'A-104','email':'u@example.com','password':'goodpassword','invite_code':'WRONG'}
    assert client.post('/api/auth/register',json=payload).status_code == 403
    payload['invite_code']='SECRET-INTERNAL'
    assert client.post('/api/auth/register',json=payload).status_code == 201
    assert client.get('/api/me').json()['email']=='u@example.com'
    assert client.post('/api/auth/logout').status_code == 200
    assert client.get('/api/me').status_code == 401
    assert client.post('/api/auth/login',json={'email':'u@example.com','password':'wrongpass'}).status_code==401
    assert client.post('/api/auth/login',json={'email':'u@example.com','password':'goodpassword'}).status_code==200

def test_owner_permission_and_booking_lifecycle(client):
    register(client,'owner@example.com','Owner')
    created=create(client)
    assert created.status_code==201, created.text
    item_id=created.json()['id']
    assert client.post('/api/bookings',json={'item_id':item_id,'duration':2}).status_code == 400
    client.post('/api/auth/logout')
    register(client,'borrower@example.com','Borrower')
    assert client.delete(f'/api/items/{item_id}').status_code == 403
    booking=client.post('/api/bookings',json={'item_id':item_id,'duration':2,'note':'Tomorrow?'})
    assert booking.status_code==201, booking.text
    bid=booking.json()['id']
    assert booking.json()['total']==100
    assert client.patch(f'/api/bookings/{bid}',json={'status':'approved'}).status_code==403
    assert client.post('/api/bookings',json={'item_id':item_id,'duration':1}).status_code==409
    client.post('/api/auth/logout')
    client.post('/api/auth/login',json={'email':'owner@example.com','password':'strongpassword11'})
    assert client.delete(f'/api/items/{item_id}').status_code==409
    assert client.patch(f'/api/bookings/{bid}',json={'status':'approved'}).status_code==200
    assert client.get('/api/items').json()==[]
    assert client.patch(f'/api/bookings/{bid}',json={'status':'returned'}).status_code==200
    assert len(client.get('/api/items').json())==1
    assert client.delete(f'/api/items/{item_id}').status_code==200

def test_free_and_paid_validation_and_ai_fallback(client):
    register(client,'person@example.com','Person')
    bad=client.post('/api/items',json={'title':'Free stuff','category':'Sports Equipment','unit':'free','price':20})
    assert bad.status_code==422
    invalid=client.post('/api/items',json={'title':'Free stuff','category':'Made up','unit':'free','price':0})
    assert invalid.status_code==422
    valid=client.post('/api/items',json={'title':'Basketball','category':'Sports Equipment','unit':'free','price':0})
    assert valid.status_code==201
    assert len(client.get('/api/items?q=basket').json())==1
    suggest=client.post('/api/ai/suggest',json={'description':'I have a basketball'})
    assert suggest.status_code==200
    assert suggest.json()['source']=='local-fallback'
