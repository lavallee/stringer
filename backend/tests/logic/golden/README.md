# Recorded cases

Stringer's rules were first written in JavaScript. These files hold what that version answered for
about 26,000 inputs, one file for each module in `stringer/logic/`, and the `test_*_recorded.py`
tests hold the Python to the same answers. A few smaller recordings are in `../../recorded.json`.

The inputs are made up. `fixtures/` holds the larger ones: two small notebooks (ferry
cancellations, clinic visits) and a table of town air readings. None of it is reporting.

The JavaScript is not in this repository, so the files cannot be regenerated. When a rule is meant
to change, change the affected cases by hand in the same commit, or delete them and write an
ordinary test for the new behaviour.
