Feature: Delta review flags changes that make code worse
  The question delta_review answers is "did this change make it worse?",
  judged against the base branch rather than as an absolute grade.

  Background:
    Given a repo on main with a parser that has nesting 5

  Scenario: A deliberately worsened function shows up as a decline
    When I nest the parser one level deeper without committing
    Then the delta verdict is "fail"
    And the decline names the function "parse" with nesting 6

  Scenario: Flattening the function is reported as a fix
    When I flatten the parser without committing
    Then the delta verdict is "pass"
    And the delta lists "deep_nesting" as fixed

  Scenario Outline: The gate decides the exit code, not the verdict
    Given the gate is "<gate>"
    When I nest the parser one level deeper without committing
    Then codehealth delta exits with <code>

    Examples:
      | gate | code |
      | warn | 0    |
      | fail | 1    |
