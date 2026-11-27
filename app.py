import streamlit as st
import os

from lesson_processor import process_lesson

st.set_page_config(
    page_title="Trading AI Brain",
    page_icon="🧠"
)

st.title("🧠 Trading AI Brain")
st.subheader("Teacher Lesson Video Upload")

st.write(
    "Upload your teacher's trading lesson video. "
    "Our system will process and save it."
)

uploaded_file = st.file_uploader(
    "Choose a lesson video",
    type=["mp4", "mov", "avi", "mkv"]
)

lesson_name = st.text_input(
    "Lesson Name",
    value="Trading Lesson"
)

if uploaded_file is not None:
    st.video(uploaded_file)

    if st.button("Process Lesson Video"):
        os.makedirs("uploaded_videos", exist_ok=True)

        video_path = os.path.join(
            "uploaded_videos",
            uploaded_file.name
        )

        with open(video_path, "wb") as file:
            file.write(uploaded_file.getbuffer())

        with st.spinner("Processing lesson video..."):
            success, message = process_lesson(video_path, lesson_name)

        if success:
            st.success(message)
        else:
            st.error(message)