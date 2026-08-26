import os
import tempfile

def test_transaction_and_dashboard():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ['DATABASE_URL'] = os.path.join(tmp, 'test.db')
        from app import create_app
        app = create_app(); client = app.test_client()
        accounts = client.get('/api/accounts').get_json()
        created = client.post('/api/transactions', json={'date':'26/08/2026','description':'Teste','beneficiary':'Teste','amount':'12,50','type':'expense','account_id':accounts[0]['id']})
        assert created.status_code == 201
        assert any(x['description']=='Teste' for x in client.get('/api/transactions').get_json())
        assert client.get('/api/dashboard').status_code == 200
