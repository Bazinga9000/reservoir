from django.db import models
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError, ObjectDoesNotExist
from django.contrib.auth.models import User
from . import google
import secrets
import functools
from collections import defaultdict, deque

class Theme(models.TextChoices):
    FLASHBANG = "flashbang", "Flashbang"
    MOCHA = "mocha", "Mocha"
    EVERFOREST = "everforest", "Everforest"
    SEAFOG = "seafog", "Seafog"
    NEON = "neon", "Neon"

class Color(models.TextChoices):
    ROSEWATER = "rosewater", "Rosewater"
    RED = "red", "Red"
    PEACH = "peach", "Peach"
    YELLOW = "yellow", "Yellow"
    GREEN = "green", "Green"
    TEAL = "teal", "Teal"
    SAPPHIRE = "sapphire", "Sapphire"
    BLUE = "blue", "Blue"
    LAVENDER = "lavender", "Lavender"

class DiscordUser(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    cached_username = models.CharField(max_length=64)

    linked_gmail = models.EmailField(blank=True, max_length=255)
    chosen_theme = models.CharField(max_length=10, choices=Theme.choices, default=Theme.SEAFOG)
    chat_color = models.CharField(max_length=9, choices=Color.choices, default=Color.BLUE)

    def __str__(self):
        return f"{self.cached_username}"

class PuzzleStatus(models.TextChoices):
    LOCKED = 'LO', "Locked"
    NOT_STARTED = 'NS', "Not Started"
    IN_PROGRESS = 'IP', "In Progress"
    STUCK = 'ST', "Stuck"
    NES = 'EX', "Now Extract Somehow" 
    SOLVED = 'SL', "Solved"

    # Return the starting priority value of a puzzle type
    @staticmethod
    def default_priority(status):
        if status == PuzzleStatus.LOCKED:
            return 0.2 # This is nonzero to account for locked metas
        elif status == PuzzleStatus.NOT_STARTED:
            return 1.3
        elif status == PuzzleStatus.IN_PROGRESS:
            return 1
        elif status == PuzzleStatus.STUCK:
            return 1.75
        elif status == PuzzleStatus.NES:
            return 2
        elif status == PuzzleStatus.SOLVED:
            return 0

class Hunt(models.Model):
    name = models.CharField(max_length=255)
    users = models.ManyToManyField(User, through="HuntMember")

    team_user = models.CharField(max_length=64)
    team_pw = models.CharField(max_length=64)

    def __str__(self):
        return f"{self.name}"
    
    def count_puzzles_of_status(self, status: PuzzleStatus):
        return self.puzzle_set.filter(status__exact=status).count()
    
    def total_puzzles(self):
        return self.puzzle_set.count()
    
    def num_locked(self):
        return self.count_puzzles_of_status(PuzzleStatus.LOCKED)

    def num_solved(self):
        return self.count_puzzles_of_status(PuzzleStatus.SOLVED)
    
    def num_available(self):
        return self.total_puzzles() - self.num_solved() - self.num_locked()
    
    def meta_solves(self):
        return self.puzzle_set.filter(status__exact=PuzzleStatus.SOLVED, is_meta__exact=True).count()

    def roundless_puzzles(self):
        return self.puzzle_set.exclude(tags__kind=TagKind.ROUND).all()

    def rounds(self):
        return self.tag_set.filter(kind=TagKind.ROUND).all()
    
    def top_prio_puzzles(self):
        puzzle_max = 10
        puzzles = self.puzzle_set.filter(~models.Q(status__exact=PuzzleStatus.SOLVED)).all()
        return sorted(puzzles, key=(lambda p: (-p.priority(), p.name)))[:puzzle_max]

class HuntMember(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    hunt = models.ForeignKey(Hunt, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "hunt"], name="user_to_hunt"
            )
        ]

class AuthLink(models.Model):
    string = models.CharField(max_length=32, primary_key=True, default=functools.partial(secrets.token_hex, 16))
    hunt = models.ForeignKey(Hunt, on_delete=models.CASCADE)

class TagKind(models.TextChoices):
    ROUND = "RD", "round"
    META = "MT", "meta-for"
    FEEDER = "FD", "feeder-for"
    CONTENT = "CT", "content"
    PRIORITY = "PT", "priority"
    OTHER = "OT", "misc"

class Tag(models.Model):
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=2, choices=TagKind.choices, default=TagKind.OTHER)
    hunt = models.ForeignKey(Hunt, on_delete=models.CASCADE)

    def __str__(self):
        return f"{TagKind(self.kind).label}: {self.name}"

    def puzzles_ordered(self):
        # TODO: human sort the name? We might have something weird like shell game with numbered puzzles that goes over 10?
        return self.puzzle_set.order_by("-is_meta", "name").all()

    def puzzles_hierarchy(self):
        # TODO: cache this somehow? feelsbad for perf
        # Rules:
        # - Each puzzle may list its children at most once, the first time it is listed. Further instances will not include its children.
        # - Higher depth puzzles will be listed first.
        # Should no child puzzles exist, the last puzzle will be automatically designated a "child."
        puzzles = list(self.puzzle_set.order_by("-is_meta", "name").all())
        children = {puzzle.id: [] for puzzle in puzzles}
        parents = {puzzle.id: [] for puzzle in puzzles}
        for puzzle in puzzles:
            try:
                children[puzzle.id] = [child.id for child in Tag.objects.get(kind=TagKind.FEEDER, name=puzzle.name).puzzle_set.all() if child.id in parents]
                for child in children[puzzle.id]:
                    parents[child].append(puzzle.id)
            except ObjectDoesNotExist:
                continue
        childrenLeft = {puzzle.id: len(children[puzzle.id]) for puzzle in puzzles}
        q = deque()
        depth = {puzzle.id: -1 for puzzle in puzzles}
        proc = 0
        N = len(puzzles)
        for p, v in childrenLeft.items():
            if v == 0:
                depth[p] = 0
                q.append(p)
        while proc < N:
            if len(q) > 0:
                t = q.popleft()
            else:
                t = next(iter(childrenLeft))
                depth[t] = 0 if len(children[t]) == 0 else (max(depth.get(c, 0) for c in children[t])+1)
                del childrenLeft[t]
            proc += 1
            for p in parents[t]:
                if depth[p] >= 0:
                    continue
                childrenLeft[p] -= 1
                if childrenLeft[p] == 0:
                    del childrenLeft[p]
                    q.append(p)
                    depth[p] = max(depth.get(c, 0) for c in children[p])+1
        puzzles.sort(key=lambda p: (-depth[p.id], not p.is_meta, p.name), reverse=False) # Descending order of depth, metas before nonmetas, alphabetical order
        puzzle_lookup = {puzzle.id: puzzle for puzzle in puzzles}
        # Ascending order for stack purposes.
        for puzzle in children:
            children[puzzle].sort(key=lambda p: (-depth[p], not puzzle_lookup[p].is_meta, puzzle_lookup[p].name), reverse=True) 
        seen = {puzzle.id: False for puzzle in puzzles}
        output = []
        st = []
        for pid in puzzle_lookup:
            if seen[pid]:
                continue
            st.append(pid)
            while len(st):
                t = st.pop()
                if t == "(" or t == ")":
                    output.append(t)
                    continue
                output.append(puzzle_lookup[t])
                if not seen[t] and len(children[t]):
                    st.append(")")
                    for child in children[t]:
                        st.append(child)
                    st.append("(")
                seen[t] = True
        assert output.count("(") == output.count(")")
        return output

    ## Deprecating for now. May reactivate later.
    # # An extra multiplier on the puzzles of this round based on its meta structure
    # def priority_multiplier(self):
    #     num_metas = self.puzzle_set.filter(is_meta=True).count()

    #     # This round has no metas, no adjustment
    #     if num_metas == 0:
    #         return 1
        
    #     solved_metas = self.puzzle_set.filter(models.Q(is_meta=True) & models.Q(status=PuzzleStatus.SOLVED)).count()
    #     unsolved_metas = num_metas - solved_metas

    #     # This round has metas, but all of them are solved, so we lower the round's priority
    #     if unsolved_metas == 0:
    #         return 0.25 # Nonzero in case a feeder used elsewhere is prioritized
        
    #     # This round has exactly one unsolved meta and no other metas. Give it massive priority. 
    #     if num_metas == unsolved_metas and num_metas == 1:
    #         return 10
        
    #     # TODO: if we ever explicitly enable setting puzzles as feeders to metas, account for that
    #     num_feeders = self.puzzle_set.filter(is_meta=False).count()

    #     # This round has only metas. It's probably *extremely* important. Give it brobdingnagian priority.
    #     if num_feeders == 0:
    #         return 50

    #     # This round has multiple metas and some non-meta feeders and thus something weird is going on. 
    #     # It is not quite as important as a feederless round, but still more important than a 1 meta round
    #     # so we give it a merely falstaffian priority 
    #     return 25


class Puzzle(models.Model):
    name = models.CharField(max_length=255)
    hunt = models.ForeignKey(Hunt, on_delete=models.CASCADE)
    tags = models.ManyToManyField(Tag, through="PuzzleTagField")
    url = models.URLField()
    is_meta = models.BooleanField(default=False)
    sheet_id = models.CharField(max_length=255, default="")
    description = models.CharField(max_length=1000, default="")

    status = models.CharField(max_length=2, choices=PuzzleStatus.choices, default=PuzzleStatus.LOCKED)

    def __str__(self):
        return f"{self.name}"
    
    def regenerate_puzzle_sheet(self):
        # This won't delete the old sheet, but it will make the site show you the new one.
        self.sheet_id = google.make_puzzle_sheet(f"{self.name}")
        self.save()

    def rename_puzzle_sheet(self):
        google.rename_sheet(self.sheet_id, self.name)

    def sheet_url(self):
        # Make a sheet if one does not exist
        if self.sheet_id == "":
            self.regenerate_puzzle_sheet()
        
        return f"https://docs.google.com/spreadsheets/d/{self.sheet_id}/edit"
    
    def priority(self):
        # Solved puzzles have 0 priority, no need to do any further math
        if self.status == PuzzleStatus.SOLVED:
            return 0
        
        priority = PuzzleStatus.default_priority(self.status)

        ## Disabling for now since rounds are getting refactored.
        # for hunt_round in self.rounds.all():
        #     priority *= hunt_round.priority_multiplier()

        # Metas are highly prioritized above and beyond their round multipliers
        if self.is_meta:
            priority *= 10

        # An unsolved puzzle with answers??? How strange. Give it a priority boost.
        if self.answer_set.count() > 0:
            priority *= 1.5

        return priority
    
    def rounds(self):
        return self.tags.filter(kind=TagKind.ROUND)


class PuzzleTagField(models.Model):
    puzzle = models.ForeignKey(Puzzle, on_delete=models.CASCADE)
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)
    
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["puzzle", "tag"], name="no_duplicate_links"),
        ]

    def clean(self):
        if self.puzzle.hunt.id != self.tag.hunt.id:
                raise ValidationError(f"Tag {self.tag.name} is not in hunt {self.puzzle.hunt.name}")

class Answer(models.Model):
    answer_text = models.CharField(max_length=255)
    puzzle = models.ForeignKey(Puzzle, on_delete=models.CASCADE)

    def __str__(self):
        return f"{self.answer_text}"


class ChatMessage(models.Model):
    puzzle = models.ForeignKey(Puzzle, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    sent_date = models.DateTimeField(auto_now_add=True)
    content = models.TextField()
    is_system = models.BooleanField(default=False)

    class Meta:
        constraints = [
            # is_system true => user null
            models.CheckConstraint(
                condition = models.Q(is_system=False) | models.Q(user__isnull=True),
                name = "system_messages_have_null_user"),
        ]


    def __str__(self):
        return self.content
