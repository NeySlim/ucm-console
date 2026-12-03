# User guide

Every page reads what the collector last kept, on the scope chosen at the top of the rail: choosing a label narrows every figure and every list to the instances that carry it. An instance the console could not read again is listed with "Not read", never counted as in order.

## Expiry

Expiry lists everything that stops working on a date across the scope, soonest first: the nearest end of a certification authority of each instance (counted by the instance, so no CA is named: "A CA expires in 21 days"), the key this console uses on each instance, and the TLS certificate of each instance. Choose the horizon with **30 days**, **90 days** (the default) or **12 months**; an end already past stays listed.

The Horizon card places each line on a time axis, one row per kind: red within 30 days, amber within 90, grey later. A mark names its object, instance and date, and opens the instance. The table gives the object, its kind, the instance, when it expires and how it is renewed: a console key is renewed by hand, on the instance (a key cannot extend itself); the other dates are renewed on the instance. A CA date that comes from a state the console has not read again is marked "Not read".

Revocation data (CRL, OCSP), CA names and certificate counts are not read by this version.

## Backups

Backups answers whether each instance of the scope could be restored today. Four tiles give the server's counts: instances within their objective out of those read, with the objectives that apply; instances whose last scheduled run failed; instances without a schedule; instances not read.

The table gives, per instance, its verdict (Within objective, Late, Failed, Not scheduled or Not read), when its newest archive was written, its age against the objective, the objective that applies and the outcome of its last run. The bar is twice the objective long and its vertical mark is the objective: an archive past the mark is late. The objective comes from the instance's labels, the strictest one winning (see Backup objectives in the administration guide). The console never downloads, opens or stores an archive, and never sees a backup password.

## Versions

Versions and drift shows which UCM release runs where. Releases in the fleet draws the instances per version and marks the current release; "Current release" names it per update channel, and its tooltip says where it comes from: the highest release an instance announced as available, otherwise the highest release running. The instance it comes from is named only when it lies inside your scope. The current release is information only: nothing on the page starts from it.

The table gives, per instance, the version it runs, its verdict against the current release of its channel, its package (DEB, RPM, container) and its database. An instance too old to be read (UCM 3.0) is "Too old".

Settings drift from a label's baseline is not read by this version.
