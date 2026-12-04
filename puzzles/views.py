from django.shortcuts import get_object_or_404, render
from django.http import HttpResponse, HttpResponseRedirect, Http404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.contrib.auth import authenticate, logout, login


from .models import Hunt, Tag, Puzzle, PuzzleStatus, Answer, AuthLink, HuntMember, TagKind
from .decorators import user_can_see_hunt, user_can_see_puzzle
from .forms import NewPuzzleForm, UpdatePuzzleForm, UpdateDiscordUserForm, NewTagForm
from os import getenv
from urllib.parse import quote

DISCORD_CLIENT_ID = getenv("DISCORD_CLIENT_ID")
RESERVOIR_HOSTNAME = getenv("RESERVOIR_HOSTNAME","localhost:8000")
DISCORD_REDIRECT_URL = f"http://{RESERVOIR_HOSTNAME}/auth"

from uuid import uuid4

def login_view(request):
    state = uuid4().hex
    request.session["state"] = state
    # request.session["next"] = request.GET.get("next")
    return HttpResponseRedirect(f"https://discord.com/oauth2/authorize?client_id={DISCORD_CLIENT_ID}&response_type=code&redirect_uri={quote(DISCORD_REDIRECT_URL)}&scope=identify&state={state}")

def auth(request):
    if "code" not in request.GET \
        or request.session.get("state") is None \
        or len(request.session.get("state")) != 32 \
        or request.session.get("state") != request.GET.get("state"):
        raise PermissionDenied
    del request.session["state"] # no reuse
    user = authenticate(request, code=request.GET.get("code"))
    if user is not None:
        login(request, user)
        # if request.session["next"] is not None:
        #     return HttpResponseRedirect(request.session["next"])
        return HttpResponseRedirect("/")
    else:
        return HttpResponseRedirect(reverse("puzzles:login"))

def logout_view(request):
    logout(request)
    return HttpResponseRedirect("/")

@login_required()
def user_page(request):
    du = request.user.discorduser

    return render(request, "puzzles/userpage.html", {
        "update_user_form": UpdateDiscordUserForm(du)
    })

@login_required()
def update_discord_user(request):
    du = request.user.discorduser

    if request.method == "POST":
        form = UpdateDiscordUserForm(du, request.POST)
        if form.is_valid():
            form.update_user(du)

    return HttpResponseRedirect(reverse("puzzles:userpage"))


@user_can_see_hunt
def bigboard(request, hunt_id):
    hunt = get_object_or_404(Hunt, pk=hunt_id)

    return render(request, "puzzles/bigboard.html", {
        "hunt": hunt,
        "new_puzzle_form": NewPuzzleForm(hunt),
        "new_tag_form": NewTagForm(hunt)
    })

@user_can_see_puzzle
def puzzlepage(request, puzzle_id):
    puzzle = get_object_or_404(Puzzle, pk=puzzle_id)
    return render(request, "puzzles/puzzlepage.html", {
        "puzzle": puzzle,
        "update_puzzle_form": UpdatePuzzleForm(puzzle)
    })

@user_can_see_puzzle
def update(request, puzzle_id):
    puzzle = get_object_or_404(Puzzle, pk=puzzle_id)

    if request.method == "POST":
        form = UpdatePuzzleForm(puzzle, request.POST)
        if form.is_valid():
            form.update_puzzle(puzzle)

        # todo: there is definitely a better way to handle answer deletion
        for answer in puzzle.answer_set.all():
            if request.POST.get(f"delete_answer_{answer.id}", False):
                answer.delete()

    return HttpResponseRedirect(reverse("puzzles:puzzlepage", args=(puzzle.id,)))

@user_can_see_hunt
def new_tag(request, hunt_id):
    hunt = get_object_or_404(Hunt, pk=hunt_id)

    if request.method == "POST":
        form = NewTagForm(hunt, request.POST)
        if form.is_valid():
            tag = form.create_tag()
            tag.save()
            if tag.kind == TagKind.ROUND:
                mt_tag = Tag(kind=TagKind.META, name=tag.name, hunt_id=tag.hunt_id)
                mt_tag.save()

    return HttpResponseRedirect(reverse("puzzles:bigboard", args=(hunt.id,)))

@user_can_see_hunt
def new_puzzle(request, hunt_id):
    hunt = get_object_or_404(Hunt, pk=hunt_id)

    if request.method == "POST":
        form = NewPuzzleForm(hunt, request.POST)
        if form.is_valid():
            puzzle = form.make_puzzle()
            puzzle.save()
            if puzzle.is_meta:
                mt_tag = Tag(kind=TagKind.FEEDER, name=puzzle.name, hunt_id=puzzle.hunt_id)
                mt_tag.save()

    return HttpResponseRedirect(reverse("puzzles:bigboard", args=(hunt.id,)))

def landing(request):
    return render(request, "puzzles/landing.html", {
        "hunts": request.user.hunt_set.all() if request.user.is_authenticated else [],
        "team_name": getenv("TEAM_NAME")
    })

@login_required()
def authlink(request, authlink):
    link = get_object_or_404(AuthLink, string=authlink)
    membership = HuntMember.objects.get_or_create(user=request.user, hunt=link.hunt)
    return HttpResponseRedirect(reverse("puzzles:bigboard", args=(link.hunt.id, )))
