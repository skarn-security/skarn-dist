# AI coding security readout - Halite Group (fixture) - July 2026

## Executive summary

Skarn scanned the AI coding activity of 2 machines for Halite Group (fixture) in July 2026. Only 1 of 4 expected machines is current; the Coverage section names the 3 that are not. 7 findings are open (2 critical, 3 high, 1 medium and 1 low), across both machines. The most exposed machine scores 72 of 100, down 6 points from June 2026. Total findings moved 13 -> 7 and the fleet-average risk score 45 -> 58. 7 risk areas are material this month; the three that rank highest are expanded below, each ending with the decision it asks of leadership. The one decision that cannot wait: set the rotation deadline for the outstanding critical exposure and the condition for blocking the next one.

## Coverage

1 of 4 expected machines is reporting: davor.plesa has not scanned inside the 7-day window; petra.kalan and sanjin.oreb reported in June 2026 but are absent from this aggregate. Every figure below describes only the machines that reported: a silent machine is a blind spot, not a clean one. Read this section first when comparing months - a falling risk number over shrinking coverage is not an improvement.

## Movements

Against the June 2026 aggregate:

- Fleet risk: most exposed machine 78 -> 72 (down 6 points); fleet average 45 -> 58.
- Findings: 13 -> 7 in total (critical 3 -> 2, high 4 -> 3, medium 2 -> 1, low 4 -> 1).
- Attack chains: 3 -> 2; 1 spans more than one session.
- Activity: 8 AI coding sessions this period (10 in June 2026).
- Fleet membership: joined: davor.plesa and mira.tosk; stopped reporting: petra.kalan and sanjin.oreb.

## The three risks that matter

7 risk areas are material this month, ranked by severity, then volume, then how many machines they touch. The three highest are expanded here; the remaining 4 (Reporting coverage gap, Medium-severity findings, Detection without enforcement and Low-severity findings) stay tracked in the comparison data and surface here if they move.

### Risk 1: Critical credential exposure

2 critical findings sit on 1 of 2 machines. A critical finding is a live credential or a proven exfiltration path captured in an AI coding session, usable as-is by anyone who reads the session file. Down from 3 in June 2026 - remediation is working, and what remains is an exposure to close, not a trend to watch. The decision for leadership: set the rotation deadline for what remains open, and decide whether critical findings should be blocked at the moment they happen rather than reported afterward.

### Risk 2: Attack chains

2 attack chains are open on 1 of 2 machines, including 1 spanning more than one session. A chain is separate findings composing into a path an attacker could follow end to end, which makes it a stronger signal than any single finding. Down from 3 in June 2026. The decision for leadership: give chain-forming findings a tighter remediation clock than isolated ones, and name the owner who closes what is open.

### Risk 3: High-severity exposure

3 high findings sit on 2 of 2 machines. A high finding is an exposure one step short of exploitable, which makes this the pool the next critical comes from. Down from 4 in June 2026. The decision for leadership: set the triage bar - every high finding either enters the accepted baseline with a named owner or carries a remediation date inside this cycle.

## Actions

- Rotate the 2 outstanding critical exposures; next month's readout verifies the count reached zero.
- Assign an owner to each of the 2 open attack chains; chain-forming findings jump the remediation queue.
- Triage the 3 high findings: each either enters the accepted baseline with a named owner or carries a remediation date inside this cycle.
- Restore reporting on davor.plesa; a silent machine is a blind spot.
- Account for petra.kalan and sanjin.oreb: reported in June 2026, absent from this aggregate.
- Decide the enforcement condition: 1 of 2 machines currently observes without blocking.
- Keep the 2 medium and low findings in the monthly triage loop so they do not age upward.
- Keep this month's aggregate file: the next readout reads it as the prior and reports trajectory against it.
