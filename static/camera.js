function setupCamera(prefix) {
  const fileBtn     = document.getElementById(`${prefix}-source-file`);
  const webcamBtn   = document.getElementById(`${prefix}-source-webcam`);
  const fileSection = document.getElementById(`${prefix}-file-section`);
  const camSection  = document.getElementById(`${prefix}-cam-section`);
  const video       = document.getElementById(`${prefix}-video`);
  const canvas      = document.getElementById(`${prefix}-canvas`);
  const captureBtn  = document.getElementById(`${prefix}-capture`);
  const retakeBtn   = document.getElementById(`${prefix}-retake`);
  const preview     = document.getElementById(`${prefix}-preview`);
  const fileInput   = document.querySelector(`input[name="${prefix}_image"]`);

  const filePreview = document.getElementById(`${prefix}-file-preview`);

  fileInput.addEventListener('change', () => {
    const file = fileInput.files[0];
    if (!file) { filePreview.classList.add('hidden'); return; }
    filePreview.src = URL.createObjectURL(file);
    filePreview.classList.remove('hidden');
  });

  let stream = null;

  async function startStream() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: true });
      video.srcObject = stream;
      video.classList.remove('hidden');
      captureBtn.classList.remove('hidden');
      preview.classList.add('hidden');
      retakeBtn.classList.add('hidden');
    } catch (err) {
      alert('Could not access webcam: ' + err.message);
      fileBtn.click();
    }
  }

  function stopStream() {
    if (stream) {
      stream.getTracks().forEach(t => t.stop());
      stream = null;
    }
  }

  fileBtn.addEventListener('click', () => {
    fileBtn.classList.add('active');
    webcamBtn.classList.remove('active');
    fileSection.classList.remove('hidden');
    camSection.classList.add('hidden');
    stopStream();
    // Restore file preview if a file is selected or a stored image is on file
    if (fileInput.files.length || filePreview.getAttribute('src')) filePreview.classList.remove('hidden');
  });

  webcamBtn.addEventListener('click', () => {
    webcamBtn.classList.add('active');
    fileBtn.classList.remove('active');
    fileSection.classList.add('hidden');
    filePreview.classList.add('hidden');
    camSection.classList.remove('hidden');
    startStream();
  });

  captureBtn.addEventListener('click', () => {
    canvas.width  = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);

    preview.src = canvas.toDataURL('image/jpeg');
    preview.classList.remove('hidden');
    video.classList.add('hidden');
    captureBtn.classList.add('hidden');
    retakeBtn.classList.remove('hidden');

    canvas.toBlob(blob => {
      const file = new File([blob], `${prefix}_capture.jpg`, { type: 'image/jpeg' });
      const dt = new DataTransfer();
      dt.items.add(file);
      fileInput.files = dt.files;
    }, 'image/jpeg', 0.95);
  });

  retakeBtn.addEventListener('click', () => {
    preview.classList.add('hidden');
    retakeBtn.classList.add('hidden');
    fileInput.value = '';
    startStream();
  });
}

document.addEventListener('DOMContentLoaded', () => {
  setupCamera('before');
  setupCamera('after');

  document.getElementById('report-form').addEventListener('submit', e => {
    // Save Draft skips validation — fields and images are only required to Finalize.
    if (e.submitter && e.submitter.value === 'draft') return;

    const beforeInput = document.querySelector('input[name="before_image"]');
    const afterInput  = document.querySelector('input[name="after_image"]');
    const errorBox    = document.getElementById('image-error');
    const missing     = [];

    const requiredFields = [
      { id: 'test_conductor', label: 'Test Conductor' },
      { id: 'customer',           label: 'Customer' },
      { id: 'model_number',       label: 'Model Number' },
      { id: 'part_number',        label: 'Part Number' },
      { id: 'serial_number',      label: 'Serial Number' },
    ];

    requiredFields.forEach(f => {
      const el = document.getElementById(f.id);
      if (!el || !el.value.trim()) missing.push(f.label);
    });

    const beforeOnFile = document.querySelector('#before-file-section .file-on-file');
    const afterOnFile  = document.querySelector('#after-file-section .file-on-file');

    if (!beforeInput.files.length && !beforeOnFile) missing.push('First Ignition Photo');
    if (!afterInput.files.length  && !afterOnFile)  missing.push('Re-ignition Photo');

    if (missing.length) {
      e.preventDefault();
      errorBox.textContent = `Please fill in all required fields: ${missing.join(', ')}.`;
      errorBox.classList.remove('hidden');
      errorBox.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } else {
      errorBox.classList.add('hidden');
    }
  });
});
