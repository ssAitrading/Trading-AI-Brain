import math
import os
import uuid

import streamlit as st

from lesson_processor import process_lesson
from strategy_relationships import build_relationship_candidate
from lesson_database import (