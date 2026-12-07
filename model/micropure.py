""" MicroPure member profile: the interest quiz, each member's answers, and their suggested pages """
from datetime import datetime

from __init__ import db

# The interest quiz, as GET /api/micropure/quiz sends it. Edit the questions here. The pages need a
# question with the id "interests"; saved answers hold the option values, so relabel rather than rename them.
QUIZ = [
    {
        'id': 'interests',
        'label': 'What would you like to explore? Choose all that apply.',
        'multiple': True,
        'options': [
            {'value': 'technology', 'label': 'How EHP and the µPrep cartridge work'},
            {'value': 'research', 'label': 'The published research'},
            {'value': 'news', 'label': 'Company news and events'},
            {'value': 'people', 'label': 'The people behind MicroPure'},
            {'value': 'partnering', 'label': 'Collaborations, pilots, or funding'},
        ],
    },
    {
        'id': 'participation',
        'label': 'What best describes you?',
        'multiple': False,
        'options': [
            {'value': 'researcher', 'label': 'Researcher'},
            {'value': 'student', 'label': 'Student or educator'},
            {'value': 'industry', 'label': 'Industry professional'},
            {'value': 'funder', 'label': 'Funder or investor'},
            {'value': 'curious', 'label': 'Curious visitor'},
        ],
    },
]

# The page suggested for each interest. The frontend links only to these five paths.
RECOMMENDATIONS = {
    'technology': {'title': 'See how EHP purifies DNA', 'path': 'technology/'},
    'research': {'title': 'Read the research behind EHP', 'path': 'research/'},
    'news': {'title': 'Check the calendar for news and events', 'path': 'calendar/'},
    'people': {'title': 'Meet the MicroPure team', 'path': 'team/'},
    'partnering': {'title': 'Start a conversation about partnering', 'path': 'partner/'},
}


def check_answers(answers):
    """(cleaned answers, error). Every question must be answered with its own options; unknown keys are dropped."""
    if not isinstance(answers, dict):
        return None, 'Answers must be an object'
    cleaned = {}
    for question in QUIZ:
        values = [option['value'] for option in question['options']]
        answer = answers.get(question['id'])
        if question['multiple']:
            if not isinstance(answer, list) or not answer or any(item not in values for item in answer):
                return None, f"Choose at least one listed answer for: {question['label']}"
            cleaned[question['id']] = [value for value in values if value in answer]  # quiz order, no repeats
        else:
            if answer not in values:
                return None, f"Choose a listed answer for: {question['label']}"
            cleaned[question['id']] = answer
    return cleaned, None


class MicropureProfile(db.Model):
    """One row of quiz answers per member, made the first time they save. Deleting a user deletes it."""
    __tablename__ = 'micropure_profiles'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    answers = db.Column(db.JSON, nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False)

    user = db.relationship('User', backref=db.backref('micropure_profile', uselist=False, cascade='all, delete-orphan'))

    @staticmethod
    def save(user, name, answers):
        """Save a member's name and (already checked) answers together."""
        profile = user.micropure_profile
        if profile is None:
            profile = MicropureProfile(user_id=user.id)
            user.micropure_profile = profile
        user.name = name
        profile.answers = answers
        profile.updated_at = datetime.utcnow()
        db.session.commit()


def read_member(user):
    """The member as the profile and settings pages expect it."""
    profile = user.micropure_profile
    answers = profile.answers if profile else {}
    participation = next(question for question in QUIZ if question['id'] == 'participation')
    labels = {option['value']: option['label'] for option in participation['options']}
    return {
        'uid': user.uid,
        'name': user.name,
        'account_role': user.role,
        'participation_role': labels.get(answers.get('participation')),
        'answers': answers,
        # False again if the quiz gains a question this member has not answered
        'completed': check_answers(answers)[1] is None,
        'updated_at': profile.updated_at.isoformat() + 'Z' if profile else None,
        'recommendations': [RECOMMENDATIONS[i] for i in answers.get('interests', []) if i in RECOMMENDATIONS],
    }
