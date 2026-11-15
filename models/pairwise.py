from pydantic import BaseModel, ConfigDict, field_validator


class PairwiseQuestion(BaseModel):
    """One pre-registered pairwise question, as declared in `agents/<agent>/pairwise.yaml`.

    `form` names how responses are normalized and shown to the judge; forms are
    code, so the name is resolved there, not here.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    agent: str
    experiment: str
    baseline_prompt: str
    versions: tuple[str, ...]
    form: str
    exclude_cases: tuple[str, ...] = ()
    # padded side's win share of consistent padding pairs above which the judge
    # is called length-biased and the main result is not interpreted
    length_bias_threshold: float
    # secondary reading: pairs whose compared texts differ by less than this
    # fraction of the longer one's word count
    length_match_max_diff: float
    text: str

    @field_validator("versions")
    @classmethod
    def _versions_present(cls, value):
        if not value:
            raise ValueError("a question needs at least one version")
        return value
