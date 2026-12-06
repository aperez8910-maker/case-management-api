import os
os.environ['DATABASE_URL']='sqlite:///./test.db'
os.environ.setdefault('JWT_SECRET','test-only-secret-not-for-deployment-123456')
from app.main import app, Base, engine
from fastapi.testclient import TestClient
import pytest

@pytest.fixture
def client():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    with TestClient(app) as c: yield c
    Base.metadata.drop_all(engine)

def account(c, email):
    data={'email':email,'password':'long-test-password'}
    assert c.post('/auth/register',json=data).status_code==201
    response=c.post('/auth/login',json=data)
    assert response.status_code==200
    return {'Authorization':'Bearer '+response.json()['access_token']}

def test_crud_and_isolation(client):
    a=account(client,'a@example.com'); b=account(client,'b@example.com')
    r=client.post('/cases',headers=a,json={'title':'Synthetic case'})
    assert r.status_code==201
    path=r.headers['location']
    assert client.get(path,headers=a).status_code==200
    assert client.get(path,headers=b).status_code==404
    assert client.patch(path,headers=b,json={'status':'closed'}).status_code==404
    assert client.delete(path,headers=b).status_code==404
    assert client.get('/cases',headers=b).json()==[]
    assert client.patch(path,headers=a,json={'status':'closed'}).json()['status']=='closed'
    assert client.delete(path,headers=a).status_code==204
    assert client.get(path,headers=a).status_code==404

def test_validation_and_auth(client):
    a=account(client,'a@example.com')
    assert client.get('/cases/bad').status_code==401
    assert client.get('/cases/bad',headers=a).status_code==400
    assert client.post('/cases',headers=a,json={'title':'x','owner_id':'fake'}).status_code==400
    assert client.post('/cases',headers=a,json={}).status_code==400
    assert client.get('/auth/profile',headers=a).status_code==200
    assert client.get('/health').status_code==200
    assert client.post('/auth/login',json={'email':'a@example.com','password':'incorrect-password'}).status_code==401
