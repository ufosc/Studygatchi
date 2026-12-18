from django.db import transaction
from django.db.models import F, QuerySet
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from .models import StudyUser, Task  # TODO remove, should be serializer
from .serializers import TaskSerializer


@api_view(["GET"])
def ping(_request: Request) -> Response:
    print(type(StudyUser))
    return Response("pong")


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_task(request: Request) -> Response:
    serializer = TaskSerializer(data=request.data, context={"request": request})

    if serializer.is_valid():
        # save and return
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_task(request: Request) -> Response:
    # look up user and react accordingly if they don't exist
    try:
        if not request.user.is_active:
            return Response(status=status.HTTP_403_FORBIDDEN)

        task_id = request.query_params.get("id")
        tasks: QuerySet[Task] = Task.objects.filter(user=request.user)

        if task_id is not None:
            try:
                task = tasks.get(id=task_id)
            except (Task.DoesNotExist, ValueError):
                return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(TaskSerializer(task).data, status=status.HTTP_200_OK)

        serializer = TaskSerializer(tasks, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

    except StudyUser.DoesNotExist:
        return Response({"error": "User not found"}, status=status.HTTP_404_NOT_FOUND)


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_task(request: Request, task_id: int) -> Response:

    # Need to check if user is active, if not return 403
    if not request.user.is_active:
        return Response(
            {"error": "Inactive users cannot delete tasks"}, status=status.HTTP_403_FORBIDDEN
        )
    # Try to find the task and delete it, if it doesn't exist return 404
    try:
        task: Task = Task.objects.get(id=task_id, user=request.user)
        task.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    except Task.DoesNotExist:
        return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def update_task(request: Request, pk: int) -> Response:
    # look up user, 403 if inactive
    if not request.user.is_active:
        return Response(status=status.HTTP_403_FORBIDDEN)

    # get task to edit on valid user or 404 on not found
    try:
        task = Task.objects.get(pk=pk, user=request.user)
    except Task.DoesNotExist:
        return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)

    serializer = TaskSerializer(task, data=request.data, partial=True, context={"request": request})

    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def complete_task(request: Request, task_id: int) -> Response:
    """Marks a task as completed and pays its reward to the user."""
    if not request.user.is_active:
        return Response(status=status.HTTP_403_FORBIDDEN)

    with transaction.atomic():
        try:
            task = Task.objects.select_for_update().get(id=task_id, user=request.user)
        except Task.DoesNotExist:
            return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)

        if task.completed:
            return Response({"error": "Task already completed"}, status=status.HTTP_400_BAD_REQUEST)

        task.completed = True
        task.save(update_fields=["completed"])
        StudyUser.objects.filter(pk=request.user.pk).update(money=F("money") + task.reward)

    user = StudyUser.objects.get(pk=request.user.pk)
    return Response({"reward": task.reward, "money": user.money}, status=status.HTTP_200_OK)
