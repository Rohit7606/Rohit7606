"""Optional GraphQL providers. Project only public daily totals and file groups."""

from collections import Counter
from datetime import timedelta

from github_api import ensure

TYPES = {
    "commit": "commitCount occurredAt",
    "issue": "occurredAt",
    "pullRequest": "occurredAt",
    "pullRequestReview": "occurredAt",
}


def calendar(api, account, start, end):
    parts = []
    for kind, fields in TYPES.items():
        parts.append(
            kind
            + """ContributionsByRepository(maxRepositories:100){
          repository{visibility} contributions(first:100){totalCount pageInfo{hasNextPage} nodes{"""
            + fields
            + "}}}"
        )
    query = (
        """query($login:String!,$from:DateTime!,$to:DateTime!){
      rateLimit{cost remaining}
      user(login:$login){login contributionsCollection(from:$from,to:$to){
        restrictedContributionsCount
        contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}
        totalCommitContributions totalIssueContributions totalPullRequestContributions
        totalPullRequestReviewContributions totalRepositoryContributions
        repositoryContributions(first:100){totalCount pageInfo{hasNextPage} nodes{occurredAt repository{visibility}}}
        """
        + " ".join(parts)
        + "}}}"
    )
    data = api.query(
        query,
        {
            "login": account,
            "from": str(start) + "T00:00:00Z",
            "to": str(end) + "T23:59:59Z",
        },
    )
    ensure(data["user"]["login"] == account)
    c = data["user"]["contributionsCollection"]
    if (
        any(
            group["contributions"]["pageInfo"]["hasNextPage"]
            for kind in TYPES
            for group in c[kind + "ContributionsByRepository"]
        )
        or c["repositoryContributions"]["pageInfo"]["hasNextPage"]
    ):
        ensure(start < end, "calendar-cap")
        mid = start + timedelta(days=(end - start).days // 2)
        a, b = (
            calendar(api, account, start, mid),
            calendar(api, account, mid + timedelta(days=1), end),
        )
        return {
            "kind": "github" if a["kind"] == b["kind"] == "github" else "public-events",
            "daily": a["daily"] + b["daily"],
            "categories": {
                k: a["categories"][k] + b["categories"][k] for k in a["categories"]
            },
        }
    return calendar_counts(c, start, end)


def calendar_counts(c, start, end):
    # Even an authenticated owner's calendar may include private or restricted work.
    counts = Counter()
    totals = {}
    eligible = c["restrictedContributionsCount"] == 0
    for kind in [*TYPES, "repository"]:
        groups = (
            [{"contributions": c["repositoryContributions"]}]
            if kind == "repository"
            else c[kind + "ContributionsByRepository"]
        )
        seen = 0
        totals[kind] = 0
        for group in groups:
            rows = group["contributions"]
            ensure(rows["pageInfo"]["hasNextPage"] is False, "calendar-cap")
            for n in rows["nodes"]:
                weight = n["commitCount"] if kind == "commit" else 1
                ensure(type(weight) is int and weight > 0)
                seen += weight
                if (n if kind == "repository" else group)["repository"][
                    "visibility"
                ] != "PUBLIC":
                    eligible = False
                    continue
                day = n["occurredAt"][:10]
                ensure(str(start) <= day <= str(end), "calendar-bounds")
                counts[day] += weight
                totals[kind] += weight
        ensure(
            seen == c["total" + kind[0].upper() + kind[1:] + "Contributions"],
            "calendar-cap",
        )
    days = [str(start + timedelta(days=i)) for i in range((end - start).days + 1)]
    verified = [counts[d] for d in days]
    cal = c["contributionCalendar"]
    pairs = [
        (row["date"], row["contributionCount"])
        for week in cal["weeks"]
        for row in week["contributionDays"]
    ]
    # Only use the native calendar when every day reconciles to public contributions.
    exact = (
        eligible
        and sum(verified) == cal["totalContributions"]
        and pairs == list(zip(days, verified))
    )
    return {
        "kind": "github" if exact else "public-events",
        "daily": verified,
        "categories": totals,
    }
