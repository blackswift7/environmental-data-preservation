def render_text(run):
    """Return the recovery report for people."""
    report = run.report
    counts, seconds = report["observations"], report["seconds"]
    same = {True: "yes", False: "NO", None: "not available here"}
    return "\n".join(
        [
            f"Recovery report, run {run.pk}: {run.status}",
            f"  Package SHA-256:       {run.package_sha256}",
            f"  Restored into:         {run.target_database}",
            f"  Observations:          {counts['original']} original, "
            f"{counts['restored']} restored",
            f"  Missing/added/changed: {counts['missing']}/{counts['added']}/{counts['changed']}",
            f"  Identical documents:   {sum(report['documents'].values())} of "
            f"{len(report['documents'])}",
            f"  Same as original database:   {same[report['same_as_original_database']]}",
            f"  Same package when exported:  {same[report['same_package_when_exported_again']]}",
            f"  Seconds: verify {seconds['verify']}, restore {seconds['restore']}, "
            f"compare {seconds['compare']}",
        ]
    )
