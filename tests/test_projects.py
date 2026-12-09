from app import db


def test_projects_page_without_database(client, no_db):
    r = client.get("/projects")
    assert r.status_code == 200
    assert "not configured" in r.text


def test_create_and_list_project(client, clean_db):
    r = client.post(
        "/projects",
        data={"name": "Mobile banking", "description": "Demo"},
        follow_redirects=False,
    )
    assert r.status_code == 303

    page = client.get("/projects")
    assert "Mobile banking" in page.text


def test_empty_name_is_rejected(client, clean_db):
    r = client.post("/projects", data={"name": "   "}, follow_redirects=False)
    assert r.status_code == 303
    assert "error=" in r.headers["location"]
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM projects").fetchone()["n"] == 0


def test_too_long_name_is_rejected(client, clean_db):
    r = client.post("/projects", data={"name": "x" * 121}, follow_redirects=False)
    assert "error=" in r.headers["location"]


def test_html_in_name_is_escaped(client, clean_db):
    client.post("/projects", data={"name": "<script>alert(1)</script>"})
    page = client.get("/projects")
    assert "<script>alert(1)</script>" not in page.text
    assert "&lt;script&gt;" in page.text


def test_readyz_with_database(client, clean_db):
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json()["database"] == "ok"


def test_project_detail_shows_only_its_epics(client, clean_db):
    client.post("/projects", data={"name": "Mobile banking", "description": "Demo"})
    client.post("/projects", data={"name": "Other project"})

    with db.connect() as conn:
        project_id = conn.execute("SELECT id FROM projects WHERE name = %s", ("Mobile banking",)).fetchone()[
            "id"
        ]
        other_id = conn.execute("SELECT id FROM projects WHERE name = %s", ("Other project",)).fetchone()[
            "id"
        ]
        conn.execute(
            "INSERT INTO epics (project_id, title, priority) VALUES (%s, %s, %s)",
            (project_id, "Payments", "high"),
        )
        conn.execute(
            "INSERT INTO epics (project_id, title) VALUES (%s, %s)",
            (other_id, "Unrelated epic"),
        )

    listing = client.get("/projects")
    assert f'href="/projects/{project_id}"' in listing.text

    page = client.get(f"/projects/{project_id}")
    assert page.status_code == 200
    assert "Mobile banking" in page.text
    assert "Demo" in page.text
    assert "Payments" in page.text
    assert ">high</span>" in page.text
    assert "Unrelated epic" not in page.text


def test_project_detail_returns_404_for_missing_project(client, clean_db):
    page = client.get("/projects/1")
    assert page.status_code == 404


def test_project_detail_without_database(client, no_db):
    page = client.get("/projects/1")
    assert page.status_code == 503
