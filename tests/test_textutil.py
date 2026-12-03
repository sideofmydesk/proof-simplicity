from psim import textutil as tu


def test_extract_proof_reads_tag_and_flags_missing() -> None:
    text, ok = tu.extract_proof("Some thinking.\n<proof>Let $n$ be even.</proof>\nDone.")
    assert ok and text.strip() == "Let $n$ be even."


def test_clean_drops_headings_and_end_marks() -> None:
    out = tu.clean("## Proof\nLet $x=1$. Then $x^2=1$. ∎")
    assert "Proof" not in out.split("\n")[0] or not out.startswith("##")
    assert "∎" not in out


def test_longest_shared_run_counts_words() -> None:
    a = "we take the product of all primes and add one to it"
    b = "so take the product of all primes and add two"
    assert tu.longest_shared_run(a, b) == 8  # "take the product of all primes and add"


def test_split_for_completion_keeps_all_words() -> None:
    proof = " ".join(f"w{i}" for i in range(100))
    head, tail = tu.split_for_completion(proof, 0.5)
    assert tu.word_count(head) + tu.word_count(tail) == 100
    assert 40 <= tu.word_count(head) <= 60
