def execution_metadata(authority, *, opener, token, deadline, output):
    actual, artifact, producer = (authority[key] for key in ("actual", "artifact", "producer"))
    paths = {
        "run": "/actions/runs/" + str(actual["run_id"]),
        "jobs": "/actions/runs/" + str(actual["run_id"]) + "/jobs?per_page=100",
        "artifact": "/actions/artifacts/" + str(artifact["id"]),
        "commit": "/commits/" + actual["qualifier"],
        "workflow": "/contents/" + WORKFLOW + "?ref=" + actual["qualifier"],
    }
    values, observed = {}, {}
    for name, path in paths.items():
        value, raw = api_json(path, opener=opener, token=token, deadline=deadline)
        write_new(output / (name + ".json"), raw)
        values[name], observed[name] = value, identity(raw)
    run, jobs, found, commit, workflow = (values[key] for key in paths)
    require(run["id"] == actual["run_id"] and run["head_sha"] == actual["qualifier"]
            and run["run_attempt"] == actual["attempt"] and run["status"] == "completed"
            and run["conclusion"] == "success" and run["path"] == WORKFLOW
            and run["repository"]["full_name"] == REPOSITORY,
            "The complete successful installed-owner run identity differs.")
    require(jobs["total_count"] == len(jobs["jobs"]) == 1,
            "The original installed-owner job is ambiguous.")
    job = jobs["jobs"][0]
    require(job["id"] == actual["job_id"] and job["run_id"] == actual["run_id"]
            and job["run_attempt"] == actual["attempt"] and job["head_sha"] == actual["qualifier"]
            and job["name"] == "installed-owner" and job["status"] == "completed"
            and job["conclusion"] == "success",
            "The exact installed-owner job is not completely successful.")
    steps = job["steps"]
    require(type(steps) is list and 0 < len(steps) <= 100
            and all(type(item) is dict and integer(item.get("number"), 1, 100)
                    and item.get("status") == "completed" and item.get("conclusion") == "success"
                    and type(item.get("name")) is str for item in steps)
            and len({item["number"] for item in steps}) == len(steps),
            "The original complete job steps are ambiguous or unsuccessful.")
    names = [item["name"] for item in steps]
    require(all(names.count(name) == 1 for name in REQUIRED_STEPS),
            "An installed source, model, after-audit or cleanup step is missing.")
    require(found["id"] == artifact["id"] and found["name"] == artifact["name"]
            and found["size_in_bytes"] == artifact["bytes"]
            and found["digest"] == "sha256:" + artifact["sha256"] and found["expired"] is False
            and found["workflow_run"]["id"] == actual["run_id"]
            and found["workflow_run"]["head_sha"] == actual["qualifier"],
            "The exact original installed artifact metadata differs.")
    require(commit["sha"] == actual["qualifier"] and commit["commit"]["tree"]["sha"] == actual["tree"],
            "The installed qualifier commit/tree pair differs.")
    require(workflow["type"] == "file" and workflow["path"] == WORKFLOW
            and workflow["sha"] == producer["workflow_blob"] and workflow["encoding"] == "base64",
            "The installed producer workflow is not in the admitted commit.")
    source = base64.b64decode("".join(workflow["content"].split()), validate=True)
    require(0 < len(source) <= 256*1024 and blob(source) == producer["workflow_blob"],
            "The complete producer workflow bytes differ.")
    return {"metadata_originals": observed,
            "steps": [{"number": item["number"], "name": item["name"],
                       "conclusion": item["conclusion"]} for item in steps],
            "workflow": {"blob": blob(source), **identity(source)}}
