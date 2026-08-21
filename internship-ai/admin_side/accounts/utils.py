from django.conf import settings
from google import genai


def _get_value(obj, *names, default="Not specified"):
    for name in names:
        if hasattr(obj, name):
            value = getattr(obj, name)

            if value is not None and str(value).strip():
                return str(value)

    return default


def recommend_internships(student, programs, answers):

    api_key = getattr(settings, "GOOGLE_API_KEY", None)

    if not api_key:
        raise ValueError("Google API key is not configured.")

    programs = list(programs)

    if not programs:
        return "No internships are currently available."

    client = genai.Client(api_key=api_key)

    # -----------------------------
    # Student
    # -----------------------------

    student_name = (
        student.get_full_name()
        if hasattr(student, "get_full_name")
        else ""
    )

    if not student_name:
        student_name = _get_value(
            student,
            "name",
            "username",
            "email"
        )

    # -----------------------------
    # Internship data
    # -----------------------------

    internship_list = []

    for program in programs:

        institution = getattr(
            program,
            "institution",
            None
        )

        if institution:
            institution_name = _get_value(
                institution,
                "name",
                default=str(institution)
            )
        else:
            institution_name = "Not specified"

        title = _get_value(
            program,
            "title",
            default="Untitled Internship"
        )

        description = _get_value(
            program,
            "description",
            "details"
        )

        location = _get_value(
            program,
            "location",
            "place"
        )

        duration = _get_value(
            program,
            "duration"
        )

        available_seats = _get_value(
            program,
            "available_seats"
        )

        internship_list.append(
            f"""
Internship ID: {program.id}
Title: {title}
Institution: {institution_name}
Description: {description}
Location: {location}
Duration: {duration}
Available Seats: {available_seats}
""".strip()
        )

    internship_data = "\n\n".join(internship_list)

    # -----------------------------
    # Questionnaire answers
    # -----------------------------

    interest = answers.get(
        "interest",
        "Not specified"
    )

    skills = answers.get(
        "skills",
        "Not specified"
    )

    preferred_mode = answers.get(
        "mode",
        "Any"
    )

    preferred_location = answers.get(
        "location",
        "Not specified"
    )

    goal = answers.get(
        "goal",
        "Not specified"
    )

    experience = answers.get(
        "experience",
        "Not specified"
    )

    # -----------------------------
    # Prompt
    # -----------------------------

    prompt = f"""
You are an AI internship recommendation assistant.

Your job is to recommend internships based on the student's
answers to a career preference questionnaire.


STUDENT

Name: {student_name}


QUESTIONNAIRE ANSWERS

Area of Interest:
{interest}

Current Skills:
{skills}

Preferred Internship Mode:
{preferred_mode}

Preferred Location:
{preferred_location}

Career Goal:
{goal}

Experience Level:
{experience}


AVAILABLE INTERNSHIPS

{internship_data}


TASK

Analyze the student's interests, skills, preferred internship
mode, location, career goal, and experience level.

Compare them with the available internships.

Recommend the best matching internships.


RULES

1. Recommend ONLY internships from AVAILABLE INTERNSHIPS.

2. Never invent an internship.

3. Give highest importance to:
   - Area of interest
   - Skills
   - Career goal

4. Also consider:
   - Preferred location
   - Internship mode
   - Experience level
   - Internship description
   - Available seats

5. If some information is unavailable, ignore that factor.

6. Return maximum 5 internships.

7. Rank the strongest recommendation first.

8. Match percentage should represent the overall suitability
   based on the provided answers.


OUTPUT FORMAT

Internship: <title>

Institution: <institution>

Match: <percentage>%

Why this matches:
<short explanation>

--------------------------------

"""

    try:

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt
        )

    except Exception as exc:

        raise RuntimeError(
            f"Unable to generate recommendations: {exc}"
        ) from exc

    if not response.text:
        raise RuntimeError(
            "Gemini returned an empty recommendation."
        )

    return response.text.strip()