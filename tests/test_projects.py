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


def test_project_edit_prefills_form_and_saves_changes(client, clean_db):
    client.post("/projects", data={"name": "Old name", "description": "Old description"})

    edit_url = "/projects/1/edit"
    form = client.get(edit_url)
    assert form.status_code == 200
    assert 'value="Old name"' in form.text
    assert "Old description</textarea>" in form.text

    response = client.post(
        edit_url,
        data={"name": "New name", "description": "New description"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/projects/1"

    page = client.get("/projects/1")
    assert "New name" in page.text
    assert "New description" in page.text


def test_project_edit_rejects_blank_name(client, clean_db):
    client.post("/projects", data={"name": "Old name"})

    response = client.post(
        "/projects/1/edit",
        data={"name": "   "},
        follow_redirects=False,
    )

    assert response.status_code == 303
    form = client.get(response.headers["location"])
    assert "Name is required" in form.text
    assert 'value="Old name"' in form.text


def test_project_edit_returns_404_for_missing_project(client, clean_db):
    assert client.get("/projects/1/edit").status_code == 404

    response = client.post("/projects/1/edit", data={"name": "New name"})
    assert response.status_code == 404


def test_archive_project_hides_it_from_default_list(client, clean_db):
    client.post("/projects", data={"name": "Archive example"})
    client.post("/projects", data={"name": "Active example"})

    detail = client.get("/projects/1")
    assert 'action="/projects/1/archive"' in detail.text

    response = client.post("/projects/1/archive", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/projects"

    default_list = client.get("/projects")
    assert "Archive example" not in default_list.text
    assert "Active example" in default_list.text

    full_list = client.get("/projects?include_archived=true")
    assert "Archive example" in full_list.text
    assert "Active example" in full_list.text
    assert full_list.text.count('<span class="badge closed">Archived</span>') == 1

    archived_detail = client.get("/projects/1")
    assert '<span class="badge closed">Archived</span>' in archived_detail.text
    assert 'action="/projects/1/unarchive"' in archived_detail.text
    assert 'action="/projects/1/archive"' not in archived_detail.text

    response = client.post("/projects/1/unarchive", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/projects/1"
    assert "Archive example" in client.get("/projects").text

    restored_detail = client.get("/projects/1")
    assert '<span class="badge closed">Archived</span>' not in restored_detail.text
    assert 'action="/projects/1/archive"' in restored_detail.text


def test_archive_missing_project_returns_404(client, clean_db):
    response = client.post("/projects/1/archive")
    assert response.status_code == 404
    assert client.post("/projects/1/unarchive").status_code == 404


def test_archive_project_without_database_returns_503(client, no_db):
    response = client.post("/projects/1/archive")
    assert response.status_code == 503
    assert client.post("/projects/1/unarchive").status_code == 503


def test_project_edit_rejects_too_long_name(client, clean_db):
    client.post("/projects", data={"name": "Old name"})

    response = client.post(
        "/projects/1/edit",
        data={"name": "x" * 121},
        follow_redirects=False,
    )

    assert response.status_code == 303
    form = client.get(response.headers["location"])
    assert form.status_code == 200
    assert "Name is too long" in form.text
    assert 'value="Old name"' in form.text


def test_project_edit_returns_503_without_database(client, no_db):
    edit_url = "/projects/1/edit"
    assert client.get(edit_url).status_code == 503
    assert client.post(edit_url, data={"name": "New name"}).status_code == 503
