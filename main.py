import os
import uuid

import streamlit as st

from lesson_processor import process_lesson


st.set_page_config(
    page_title="Trading AI Brain",
    page_icon="📈",
    layout="wide"
)

st.title("📈 TRADING AI BRAIN")
st.success("System Started Successfully!")
st.write("Version: 0.2")

st.divider()

st.header("🎥 Teacher Lesson Upload")

lesson_name = st.text_input(
    "Lesson Name",
    "Trading Lesson"
)

uploaded_file = st.file_uploader(
    "Upload Teacher Lesson Video",
    type=["mp4", "mov", "mkv", "avi"]
)

if uploaded_file is not None:
    st.video(uploaded_file)

    if st.button("Process Lesson Video"):
        os.makedirs("uploaded_lessons", exist_ok=True)

        original_name = os.path.basename(uploaded_file.name)
        extension = os.path.splitext(original_name)[1].lower()
        allowed_extensions = {".mp4", ".mov", ".mkv", ".avi"}

        if extension not in allowed_extensions:
            st.error("Unsupported video file type.")
        else:
            unique_name = f"{uuid.uuid4().hex}{extension}"
            video_path = os.path.join("uploaded_lessons", unique_name)

            try:
                with open(video_path, "xb") as file:
                    file.write(uploaded_file.getbuffer())

                with st.spinner("AI is learning from the lesson..."):
                    success, message = process_lesson(video_path, lesson_name)

                if success:
                    st.success(message)
                else:
                    st.error(message)
            except Exception as error:
                st.error(f"Could not process uploaded lesson: {error}")
