from lotterydash.consumer_workspace import setup_steps


def test_empty_workspace():
    assert setup_steps(None) == (False, False, False, False)


def test_partial_workspace():
    assert setup_steps({"name": "Pick 3", "scan": "scan.png"}) == (
        True, True, False, False
    )


def test_approval_without_mapping_is_not_complete():
    assert setup_steps({"mapping_approved": True})[-1] is False


def test_complete_metadata():
    assert all(setup_steps({
        "name": "Pick 3", "scan": "scan.png",
        "mapping": "mapping.json", "mapping_approved": True,
    }))
