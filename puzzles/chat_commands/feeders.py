from .base_command import BaseChatCommand, tablify
from ..models import PuzzleStatus, Answer, TagKind, Tag
from channels.db import database_sync_to_async
from django.core.exceptions import ObjectDoesNotExist
import argparse

feeders_parser = argparse.ArgumentParser(
    prog = "/feeders",
    description = "Get the feeders for this puzzle",
    add_help = False,
    exit_on_error = False
)
feeders_parser.add_argument("--marked", action="store_true", help="Only get puzzles for which the feeder-for tag is present.")

class FeedersCommand(BaseChatCommand):
    def __init__(self):
        super().__init__("feeders", feeders_parser)

    async def execute(self, puzzle, args):
        if not puzzle.is_meta:
            return "Error: /feeders only works on metapuzzles"

        @database_sync_to_async
        def read():
            rounds = puzzle.tags.filter(kind=TagKind.META).all()

            if not args.marked:
                out = [["**Round**", "**Puzzle**", "**Answer**"]]
                for round_tag in puzzle.tags.filter(kind=TagKind.ROUND).all():
                    for feeder in round_tag.puzzles_ordered():
                        if feeder != puzzle:
                            for answer in feeder.answer_set.all():
                                out.append([round_tag.name, feeder.name, answer.answer_text])
            else:
                try:
                    out = [["**Puzzle**", "**Answer**"]]
                    feeder_tag = Tag.objects.get(kind=TagKind.FEEDER, name=puzzle.name, hunt_id=puzzle.hunt_id)
                    for feeder in feeder_tag.puzzle_set.all():
                        for answer in feeder.answer_set.all():
                            out.append([feeder.name, answer.answer_text])
                except ObjectDoesNotExist:
                    print(f"No feeder tag for {puzzle.name}?")
            return out
        answers = await read()
        return tablify(answers)
