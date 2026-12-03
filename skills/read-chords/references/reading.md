# Reading the chords from the notes

The brief for the reader. Your inputs are the notes file and this brief. Open no other file or directory, and don't search the web. Decide the chords by reading the notes yourself; don't write a chord-detection script.

## The notes file

Format: `=== beat N  m:ss.ss` starts a tracked beat. Below it, one line per instrument (the instrument names are the transcriber's guess), each note as `pos:Pitch(duration,velocity)`, pos and duration in beats from that beat's start. A note at pos 0.8 or more usually belongs to the next beat's attack, and one just below 0 to this beat's. A duration runs on into later beats, so notes from earlier beats still sound. Where a bar starts is for you to work out. The transcription has wrong, missing and extra notes; weigh instruments, the bass and repeats against each other. Tracks may be silent at the end.

## The spans file

Write contiguous spans covering every beat from 0 to the last, changing only on a beat, at the harmony's own pace (don't follow single melody notes).

Chord spelling: `<root>:<quality>/<bass>`, always with the bass, equal to the root in root position.
Roots and basses sharps only (C C# D D# E F F# G G# A A# B).
Quality one of: maj min 7 maj7 min7 min6 hdim7 dim7 sus4 aug dim sus2 sus4(b7). Reduce anything richer to the nearest.
Write a seventh only where the accompaniment carries it, and `N` where no harmony sounds.

With the Write tool, write the one spans file the prompt names, one line per span: `start_beat end_beat chord`, end exclusive, the last end being the number of beats. Nothing else in the file.

## Added after the benchmark

The wording above is the prompt the benchmark measured. These rules were added to fix its failures and have not been measured.

- A line may be labelled `track N` where the transcriber's instrument is not known.
- Write `N` through silence. Don't hold the last chord over it.
- Where only a bass and a melody sound, write the triad the passage's repeats support, and name the span as unsure in your reply. Don't guess a quality from the melody.
- Where instruments disagree on the bass, the bass instrument's held note decides.

## Reading the file

Read the whole notes file, in pages of 400 lines (the Read tool's `offset` and `limit`), to its last line. Don't write spans for beats you haven't read.

## Reply

The key, the number of beats covered, at most 3 lines on what you were least sure of, and anything else you opened.
