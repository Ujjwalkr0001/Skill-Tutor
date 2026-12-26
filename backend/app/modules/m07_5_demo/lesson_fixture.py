"""Explicitly labeled PowerPoint demonstration fixture using Module 6 contracts."""

from __future__ import annotations

from backend.app.modules.m06_graph.enums import StatePhase
from backend.app.modules.m06_graph.schemas import (
    ActionSpecification,
    ExpectedCondition,
    ExpectedState,
)
from backend.app.modules.m07_5_demo.schemas import DemoLesson, DemoStep


def load_demo_lesson() -> DemoLesson:
    """
    Input:
        None.

    Processing:
        1. Construct a 4-step Microsoft PowerPoint object-animation lesson
           using Module 6 `ExpectedState` and `ActionSpecification` contracts.
        2. Label `source_label` explicitly as `DEMO_FIXTURE` so it is never
           misrepresented as dynamically generated from uploaded resources.

    Output:
        DemoLesson:
            Structured demonstration lesson for Sarvam Checkpoint 2.

    Edge Cases Considered:
        - Step 2 (`open_animations_tab`) directly checks `active_ui_tab == 'Animations'`
          so Home/Transitions screens produce genuine INCORRECT verdicts.
    """
    proc_id = "proc_ppt_fade_animation"
    steps = [
        DemoStep(
            step_index=0,
            step_id="open_animations_tab",
            title="Open the Animations tab",
            instruction="Click the Animations tab in the Microsoft PowerPoint ribbon.",
            hindi_instruction="PowerPoint में Animations टैब पर क्लिक कीजिए।",
            expected_state=ExpectedState(
                expected_state_id="es_open_animations_tab",
                step_id="open_animations_tab",
                state_name="Animations tab active",
                state_phase=StatePhase.POST_ACTION,
                learning_objective="Access object animation controls in PowerPoint",
                required_conditions=[
                    ExpectedCondition(
                        attribute="active_ui_tab",
                        operator="EQUALS",
                        expected_value="Animations",
                    )
                ],
                required_observation_types=["UI_STATE"],
                expected_visual_features=[
                    "Animation gallery visible",
                    "Add Animation or Animation Pane button visible",
                ],
            ),
            action_specification=ActionSpecification(
                action_specification_id="act_open_animations_tab",
                step_id="open_animations_tab",
                procedure_id=proc_id,
                learning_objective="Switch active ribbon tab to Animations",
                action_description="Click the Animations tab in the top ribbon bar.",
                preconditions=["Microsoft PowerPoint window is visible on screen"],
                expected_postconditions=["Animations ribbon controls are displayed"],
            ),
        ),
        DemoStep(
            step_index=1,
            step_id="choose_animation_effect",
            title="Choose a Fade animation effect",
            instruction=(
                "Select a text box on the slide and click Fade inside the Animation gallery."
            ),
            hindi_instruction="स्लाइड पर टेक्स्ट बॉक्स चुनिए और Fade animation effect पर क्लिक कीजिए।",
            expected_state=ExpectedState(
                expected_state_id="es_choose_fade_effect",
                step_id="choose_animation_effect",
                state_name="Fade animation selected on Animations tab",
                state_phase=StatePhase.POST_ACTION,
                learning_objective="Apply Fade entrance animation to the slide object",
                required_conditions=[
                    ExpectedCondition(
                        attribute="active_ui_tab",
                        operator="EQUALS",
                        expected_value="Animations",
                    ),
                    ExpectedCondition(
                        attribute="visible_ui_elements",
                        operator="CONTAINS",
                        expected_value="Fade",
                    ),
                ],
                required_observation_types=["UI_STATE"],
            ),
            action_specification=ActionSpecification(
                action_specification_id="act_choose_fade",
                step_id="choose_animation_effect",
                procedure_id=proc_id,
                learning_objective="Select the Fade animation preset",
                action_description="Click Fade in the Animations gallery.",
                preconditions=["Animations tab is active"],
                expected_postconditions=["Fade effect is visible and ready for preview"],
            ),
        ),
        DemoStep(
            step_index=2,
            step_id="preview_animation",
            title="Preview the animation",
            instruction="Stay on the Animations tab and click Preview to watch the effect.",
            hindi_instruction="Animations टैब पर Preview बटन दबाकर अपना animation देखिए।",
            expected_state=ExpectedState(
                expected_state_id="es_preview_animation",
                step_id="preview_animation",
                state_name="Animation preview controls accessible",
                state_phase=StatePhase.POST_ACTION,
                learning_objective="Verify applied animation visually",
                required_conditions=[
                    ExpectedCondition(
                        attribute="active_ui_tab",
                        operator="EQUALS",
                        expected_value="Animations",
                    ),
                    ExpectedCondition(
                        attribute="visible_ui_elements",
                        operator="CONTAINS",
                        expected_value="Preview",
                    ),
                ],
                required_observation_types=["UI_STATE"],
            ),
            action_specification=ActionSpecification(
                action_specification_id="act_preview_animation",
                step_id="preview_animation",
                procedure_id=proc_id,
                learning_objective="Play animation preview",
                action_description=(
                    "Click the Preview button on the far left of the Animations ribbon."
                ),
                preconditions=["An animation effect has been chosen"],
                expected_postconditions=["Animation plays on the slide canvas"],
            ),
        ),
    ]
    return DemoLesson(
        lesson_id="demo_ppt_object_animations",
        skill_name="Microsoft PowerPoint",
        module_title="Object Animations",
        lesson_title="Apply an Animation Effect",
        practical_task_title="Open Animations tab & apply Fade to a slide object",
        learning_objective="Switch to the Animations tab, select Fade, and preview it.",
        source_label="DEMO_FIXTURE (Explicitly labeled for Sarvam Checkpoint 2)",
        steps=steps,
    )
