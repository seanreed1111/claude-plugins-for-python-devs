# Fixture: an allow comment with a reason turns one rule off for one block

```mermaid
flowchart TB
    accTitle: Steps of a release
    %% python-dev-toolkit: allow[DG002] a fixture for the allow comment
    accDescr: The steps a release goes through, in order.

    s1["Step 1"]
    s2["Step 2"]
    s3["Step 3"]
    s4["Step 4"]
    s5["Step 5"]
    s6["Step 6"]
    s7["Step 7"]
    s8["Step 8"]
    s9["Step 9"]
    s10["Step 10"]
    s11["Step 11"]
    s12["Step 12"]
    s13["Step 13"]
    s14["Step 14"]
    s15["Step 15"]
    s16["Step 16"]

    s1 --> s2
    s2 --> s3
    s3 --> s4
    s4 --> s5
    s5 --> s6
    s6 --> s7
    s7 --> s8
    s8 --> s9
    s9 --> s10
    s10 --> s11
    s11 --> s12
    s12 --> s13
    s13 --> s14
    s14 --> s15
    s15 --> s16
```

Each step runs only after the one before it passes.
