from app.retrieval.filters import AccessContext, build_where


def test_student_filter_requires_active_and_role():
    where, params = build_where(AccessContext(role="student"))
    assert "c.status = 'active'" in where
    assert "c.allowed_roles @> ARRAY[%(role)s]::text[]" in where
    assert params == {"role": "student"}
    # policy questions are not restricted by program / catalog year
    assert "program" not in where and "catalog_year" not in where


def test_faculty_filter_uses_faculty_role():
    where, params = build_where(AccessContext(role="faculty"))
    assert params["role"] == "faculty"
    assert "c.allowed_roles" in where


def test_personal_question_adds_program_and_catalog_year():
    ctx = AccessContext(role="student", program="CSAI", catalog_year=2025, personal=True)
    where, params = build_where(ctx)
    assert "(c.program = 'ALL' OR c.program = %(program)s)" in where
    assert "(c.catalog_years IS NULL OR %(catalog_year)s = ANY(c.catalog_years))" in where
    assert params == {"role": "student", "program": "CSAI", "catalog_year": 2025}


def test_personal_override_flag():
    ctx = AccessContext(role="student", program="CSAI", catalog_year=2024, personal=False)
    where, params = build_where(ctx, personal=True)
    assert "program" in params and "catalog_year" in params
    where2, params2 = build_where(ctx, personal=False)
    assert "program" not in params2 and "catalog_year" not in where2
