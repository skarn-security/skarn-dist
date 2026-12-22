# AI coding security readout - Halite Group (fixture) - July 2026

## Executive summary

Skarn scanned the AI coding activity of 2 machines for Halite Group (fixture) in July 2026. Only 2 of 3 expected machines are current; the Coverage section names the 1 that is not. 6 findings are open (1 critical, 2 high and 3 low), concentrated on 1 of 2 machines. The most exposed machine scores 61 of 100, down 17 points from June 2026. Total findings moved 13 -> 6 and the fleet-average risk score 45 -> 31. 6 risk areas are material this month; the three that rank highest are expanded below, each ending with the decision it asks of leadership. The one decision that cannot wait: set the rotation deadline for the outstanding critical exposure and the condition for blocking the next one.

## Coverage

2 of 3 expected machines are reporting: vito.arnell is on the declared roster and produced nothing at all. Every figure below describes only the machines that reported: a silent machine is a blind spot, not a clean one. Read this section first when comparing months - a falling risk number over shrinking coverage is not an improvement.

## Movements

Against the June 2026 aggregate:

- Fleet risk: most exposed machine 78 -> 61 (down 17 points); fleet average 45 -> 31.
- Findings: 13 -> 6 in total (critical 3 -> 1, high 4 -> 2, medium 2 -> 0, low 4 -> 3).
- Attack chains: 3 -> 1; the cross-session chain seen in June 2026 has not recurred.
- Activity: 13 AI coding sessions this period (10 in June 2026).
- Fleet membership: unchanged - no machines joined and none stopped reporting.

## The three risks that matter

6 risk areas are material this month, ranked by severity, then volume, then how many machines they touch. The three highest are expanded here; the remaining 3 (Reporting coverage gap, Detection without enforcement and Low-severity findings) stay tracked in the comparison data and surface here if they move.

### Risk 1: Critical credential exposure

1 critical finding sits on 1 of 2 machines. A critical finding is a live credential or a proven exfiltration path captured in an AI coding session, usable as-is by anyone who reads the session file. Down from 3 in June 2026 - remediation is working, and what remains is an exposure to close, not a trend to watch. The decision for leadership: set the rotation deadline for what remains open, and decide whether critical findings should be blocked at the moment they happen rather than reported afterward.

### Risk 2: Attack chains

1 attack chain is open on 1 of 2 machines. A chain is separate findings composing into a path an attacker could follow end to end, which makes it a stronger signal than any single finding. Down from 3 in June 2026. The cross-session chain seen in June 2026 has not recurred. The decision for leadership: give chain-forming findings a tighter remediation clock than isolated ones, and name the owner who closes what is open.

### Risk 3: High-severity exposure

2 high findings sit on 1 of 2 machines. A high finding is an exposure one step short of exploitable, which makes this the pool the next critical comes from. Down from 4 in June 2026. The decision for leadership: set the triage bar - every high finding either enters the accepted baseline with a named owner or carries a remediation date inside this cycle.

## Actions

- Rotate the outstanding critical exposure; next month's readout verifies the count reached zero.
- Assign an owner to the open attack chain; chain-forming findings jump the remediation queue.
- Triage the 2 high findings: each either enters the accepted baseline with a named owner or carries a remediation date inside this cycle.
- Chase vito.arnell: on the declared roster, nothing collected this period.
- Decide the enforcement condition: 1 of 2 machines currently observes without blocking.
- Keep the 3 low findings in the monthly triage loop so they do not age upward.
- Keep this month's aggregate file: the next readout reads it as the prior and reports trajectory against it.
