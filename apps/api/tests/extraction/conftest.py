import pytest


@pytest.fixture
def upload(make_user, sign_in):
    user = make_user()

    def send(files):
        client = sign_in(user)
        answer = client.post("/api/batches", files=[("files", (f"{t}.pdf", content)) for t, content in files.items()],
                             data={"doc_types": list(files)})
        assert answer.status_code == 201, answer.text
        return client, f"/api/batches/{answer.json()['id']}"

    return send
