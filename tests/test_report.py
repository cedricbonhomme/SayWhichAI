from saywhichai.config import Checkbox, Project
from saywhichai.gitlog import Commit, Release
from saywhichai.report import build_report, checkbox_state, recent_months

AI = Checkbox("ai", "AI-generated", ("generated with an ai tool",), "2026-11-04")
HUMAN = Checkbox("human", "Read and tested", ("read, understood and tested",), "2026-11-04")
PROJECT = Project(
    slug="demo", name="Demo", repository="demo/demo", trailer_since="2026-11-04", checkboxes=(AI, HUMAN)
)
CLAUDE = "\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"


def commit(sha, name, email, date, message):
    return Commit(sha, name, email, date + "T10:00:00+01:00", message)


def pull(number, body, messages, login="ada"):
    return {
        "number": number, "title": f"PR {number}", "url": f"https://example.org/{number}",
        "state": "MERGED", "isDraft": False, "createdAt": "2026-11-10T08:00:00Z", "body": body,
        "author": {"login": login, "__typename": "User"},
        "commits": {
            "totalCount": len(messages),
            "nodes": [
                {"commit": {"oid": str(i), "message": m, "author": {"name": "Ada", "email": "ada@example.org", "user": {"login": login}}}}
                for i, m in enumerate(messages)
            ],
        },
    }


def test_checkbox_states():
    body = "- [x] Was a significant part of it generated with an AI tool? Yes\n- [ ] I have read, understood and tested every change."
    assert checkbox_state(body, AI) == "ticked"
    assert checkbox_state(body, HUMAN) == "unticked"
    assert checkbox_state("No template here", AI) == "missing"


def test_commits_are_credited_to_people():
    commits = [
        commit("a", "Ada", "ada@example.org", "2026-10-01", "one"),
        commit("b", "Ada", "ada@example.org", "2026-11-05", "two" + CLAUDE),
        commit("c", "Ada", "ada@home.example", "2026-11-06", "three"),
        # An agent authored it for Ada: credited to her, with the agent as the model.
        commit("d", "copilot-swe-agent[bot]", "198982749+Copilot@users.noreply.github.com", "2026-11-07",
               "four\n\nCo-authored-by: Ada <ada@example.org>\n"),
        commit("e", "dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com", "2026-11-07", "bump"),
        commit("f", "Bob", "bob@example.org", "2026-11-08", "five"),
    ]
    logins = {"a": "ada", "b": "ada", "f": "bob"}
    report = build_report(PROJECT, commits, logins, None)

    ada, bob = report["contributors"]
    assert (ada["login"], ada["commits"], ada["ai_commits"]) == ("ada", 4, 2)
    assert (ada["since_commits"], ada["since_ai_commits"]) == (3, 2)
    assert (ada["ai_first"], bob["ai_first"]) == ("2026-11-05", "")
    assert report["named"]["days"] == {"2026-11-05": 1, "2026-11-07": 1}
    assert ada["families"] == {"Claude Opus": 1, "GitHub Copilot": 1}
    assert (bob["commits"], bob["ai_commits"]) == (1, 0)
    assert [other["kind"] for other in report["others"]] == ["bot"]
    assert report["totals"]["humans"] == 2
    assert "example.org" not in str(report)  # no e-mail address is published


def test_pull_requests_are_compared_with_their_commits():
    ticked = "- [x] Was a significant part of it generated with an AI tool?\n- [x] I have read, understood and tested every change"
    unticked = ticked.replace("[x]", "[ ]")
    pulls = [
        pull(1, ticked, ["a" + CLAUDE]),
        pull(2, ticked, ["a"]),
        pull(3, unticked, ["a" + CLAUDE]),
        pull(4, unticked, ["a"]),
        pull(5, "free text", ["a"]),
    ]
    report = build_report(PROJECT, [], {}, pulls)
    assert [item["disclosure"] for item in report["pulls"]["items"]] == [
        "consistent-ai", "box-without-trailer", "trailer-without-box", "consistent-none", "template-missing",
    ]
    assert report["pulls"]["items"][0]["boxes"] == {"ai": "ticked", "human": "ticked"}


def test_pull_requests_are_added_up_by_month_and_by_box():
    ticked = "- [x] Was a significant part of it generated with an AI tool?\n- [x] I have read, understood and tested every change"
    pulls = [
        pull(1, ticked, ["a" + CLAUDE]),
        pull(2, ticked.replace("[x]", "[ ]", 1), ["a"]),
        pull(3, "free text", ["a"]),
        pull(4, ticked, ["a" + CLAUDE]),
    ]
    pulls[3]["createdAt"] = "2027-01-03T08:00:00Z"
    report = build_report(PROJECT, [], {}, pulls)["pulls"]

    # Every month from the first to the last, December without a pull request included.
    assert report["months"] == [
        {"month": "2026-11", "readings": {"consistent-ai": 1, "consistent-none": 1, "template-missing": 1}},
        {"month": "2026-12", "readings": {}},
        {"month": "2027-01", "readings": {"consistent-ai": 1}},
    ]
    ai, human = report["checkboxes"]
    assert (ai["ticked"], ai["unticked"], ai["missing"]) == (2, 1, 1)
    assert (human["ticked"], human["unticked"], human["missing"]) == (3, 0, 1)
    # Nothing that names a person: the figures add pull requests up.
    assert "ada" not in str(report["months"]) + str(report["checkboxes"])


def test_boxes_not_asked_yet_are_not_counted():
    early = pull(1, "free text", ["a"])
    early["createdAt"] = "2026-10-01T08:00:00Z"
    report = build_report(PROJECT, [], {}, [early])["pulls"]
    assert report["months"] == [{"month": "2026-10", "readings": {"none": 1}}]
    assert all(box["ticked"] + box["unticked"] + box["missing"] == 0 for box in report["checkboxes"])


def test_lines_changed_follow_the_commits():
    commits = [
        commit("a", "Ada", "ada@example.org", "2026-10-01", "one"),
        commit("b", "Ada", "ada@example.org", "2026-11-05", "two" + CLAUDE),
        commit("e", "dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com", "2026-11-07", "bump"),
        commit("f", "Bob", "bob@example.org", "2026-11-08", "five"),
    ]
    lines = {"a": [10, 5], "b": [300, 100], "e": [9000, 9000]}  # nothing known of f
    report = build_report(PROJECT, commits, {}, None, lines)

    assert report["lines"]["changed"] == 415
    assert report["lines"]["named"] == 400
    assert (report["lines"]["since_changed"], report["lines"]["since_named"]) == (400, 400)
    assert report["lines"]["unknown_commits"] == 1
    # The heaviest commits: bots are left out, as in the chart.
    assert [(item["sha"], item["lines"], item["family"]) for item in report["lines"]["heaviest"]] == [
        ("b", 400, "Claude Opus"), ("a", 15, ""),
    ]
    assert report["months"][-1]["lines"] == {"none": 0, "families": {"Claude Opus": 400}}
    assert report["models"][0]["lines"] == 400
    ada = report["contributors"][0]
    assert (ada["lines"], ada["ai_lines"]) == (415, 400)


def test_recent_months_end_with_the_month_of_the_build():
    commits = [
        commit("a", "Ada", "ada@example.org", "2026-10-01", "one"),
        commit("b", "Ada", "ada@example.org", "2026-10-05", "two" + CLAUDE),
        commit("e", "dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com", "2026-10-07", "bump"),
    ]
    report = build_report(PROJECT, commits, None, None)
    report["generated_at"] = "2026-12-03T00:00:00Z"
    recent = recent_months(report, 4)
    assert recent == {"from": "2026-09", "commits": [0, 2, 0, 0], "named": [0, 1, 0, 0]}


def test_no_lines_without_github():
    report = build_report(PROJECT, [commit("a", "Ada", "ada@example.org", "2026-10-01", "one")], None, None)
    assert report["lines"] is None
    assert "lines" not in report["months"][0]


def test_what_each_release_declares():
    commits = [
        commit("a", "Ada", "ada@example.org", "2026-11-01", "first"),
        commit("b", "Ada", "ada@example.org", "2026-11-02", "second" + CLAUDE),
        commit("c", "dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com", "2026-11-03", "bump"),
        commit("d", "Ada", "ada@example.org", "2026-11-04", "third" + CLAUDE),
        commit("e", "Ada", "ada@example.org", "2026-11-05", "fourth"),
    ]
    releases = [
        Release("v1.0", "2026-11-02", frozenset({"a", "b"})),
        Release("v1.0.1", "2026-11-03", frozenset({"c"})),  # only a bot: not listed
        Release("v1.1", "2026-11-04", frozenset({"d", "not-on-the-branch"})),
    ]
    report = build_report(PROJECT, commits, None, None, None, releases)
    assert report["releases"] == {
        "items": [
            {"name": "v1.0", "date": "2026-11-02", "commits": 2, "named": 1},
            {"name": "v1.1", "date": "2026-11-04", "commits": 1, "named": 1},
        ],
        "unreleased": {"commits": 1, "named": 0},
    }


def test_a_project_without_a_tag_has_no_releases():
    commits = [commit("a", "Ada", "ada@example.org", "2026-11-01", "first")]
    assert build_report(PROJECT, commits, None, None)["releases"] is None


def test_kinds_and_scopes_of_commits(monkeypatch):
    import re

    from saywhichai.config import Subjects

    subjects = Subjects(re.compile(r"^(?P<kind>[a-z]+):\s*(?:\[(?P<scope>[^\]]+)\])?", re.I), {"docs": "doc"})
    project = Project(slug="demo", name="Demo", repository="demo/demo", subjects=subjects)
    monkeypatch.setattr("saywhichai.report.SUBJECT_MIN", 1)
    commits = [
        # Before the first commit naming a model: not counted.
        commit("a", "Ada", "ada@example.org", "2026-10-01", "fix: [security] old"),
        commit("b", "Ada", "ada@example.org", "2026-11-01", "fix: [security] one" + CLAUDE),
        commit("c", "Ada", "ada@example.org", "2026-11-02", "fix: [security] two"),
        commit("d", "Ada", "ada@example.org", "2026-11-03", "new: [docs] three" + CLAUDE),
        commit("e", "Ada", "ada@example.org", "2026-11-04", "Changed things"),
        commit("f", "dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com", "2026-11-05", "fix: [deps] bump"),
    ]
    facts = build_report(project, commits, None, None)["subjects"]
    assert facts["from"] == "2026-11-01"
    assert (facts["commits"], facts["named"]) == (4, 2)
    assert facts["unmatched"] == {"commits": 1, "named": 0}
    assert facts["kinds"]["items"] == [{"id": "fix", "commits": 2, "named": 1}, {"id": "new", "commits": 1, "named": 1}]
    assert facts["scopes"]["items"] == [{"id": "security", "commits": 2, "named": 1}, {"id": "doc", "commits": 1, "named": 1}]
    assert facts["scopes"]["others"] == {"count": 0, "commits": 0, "named": 0}
    assert build_report(PROJECT, commits, None, None)["subjects"] is None


def test_a_kind_with_few_commits_is_added_up_with_the_others():
    import re

    from saywhichai.config import Subjects

    project = Project(slug="demo", name="Demo", repository="demo/demo",
                      subjects=Subjects(re.compile(r"^(?P<kind>[a-z]+):", re.I)))
    commits = [commit(str(i), "Ada", "ada@example.org", "2026-11-01", "fix: x" + CLAUDE * (i % 2)) for i in range(10)]
    commits += [commit("p", "Ada", "ada@example.org", "2026-11-02", "perf: y" + CLAUDE)]
    kinds = build_report(project, commits, None, None)["subjects"]["kinds"]
    assert kinds == {
        "items": [{"id": "fix", "commits": 10, "named": 5}],
        "others": {"count": 1, "commits": 1, "named": 1},
    }


def test_commits_cited_by_vulnerability_records():
    import re

    from saywhichai.config import Subjects

    subjects = Subjects(re.compile(r"^(?P<kind>[a-z]+):\s*(?:\[(?P<scope>[^\]]+)\])?", re.I))
    project = Project(slug="demo", name="Demo", repository="demo/demo", subjects=subjects)
    commits = [
        commit("a", "Ada", "ada@example.org", "2026-10-01", "fix: [security] old"),
        commit("b", "Ada", "ada@example.org", "2026-11-01", "chg: [ui] one" + CLAUDE),
        commit("c", "Ada", "ada@example.org", "2026-11-02", "fix: [security] two" + CLAUDE),
        commit("d", "Ada", "ada@example.org", "2026-11-03", "fix: [api] three"),
    ]
    cited = {"a": ["CVE-2026-1"], "c": ["CVE-2026-2", "GHSA-xxxx"], "d": ["CVE-2026-3"]}
    facts = build_report(project, commits, None, None, None, None, cited)["advisories"]
    assert (facts["from"], facts["commits"], facts["named"], facts["earlier"]) == ("2026-11-01", 3, 2, 1)
    assert [(item["sha"], item["ids"], item["named"], item["labelled"]) for item in facts["items"]] == [
        ("d", ["CVE-2026-3"], False, False),
        ("c", ["CVE-2026-2", "GHSA-xxxx"], True, True),
    ]
    assert build_report(PROJECT, commits, None, None)["advisories"] is None
