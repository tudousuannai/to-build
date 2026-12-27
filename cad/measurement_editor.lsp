;;; T13 CAD editor prototype. Load after survey_solver.lsp.

(defun svt13:replace-project-p ()
  (initget "Proceed Keep")
  (equal (getkword "\nStart over with a new rectangle [Proceed/Keep] <Keep>: ") "Proceed"))

(defun svt13:confidence (prompt / answer)
  (initget "Normal High Low Locked")
  (setq answer (getkword prompt))
  (if answer (strcase answer t)))

(defun svt13:record (reading / confidence)
  (setq confidence (svt13:confidence "\nConfidence [Normal/High/Low/Locked] <Normal>: ")
        reading (append reading (list (if confidence confidence "normal") nil nil))
        svt11:measurements (append svt11:measurements (list reading))
        svt11:job nil svt15:confirmation nil)
  (svt13:notes))

(defun svt13:index (/ token number)
  (setq token (strcase (getstring "\nMeasurement ID (for example M1): ")))
  (if (= (substr token 1 1) "M")
    (progn
      (setq number (atoi (substr token 2)))
      (if (and (> number 0) (<= number (length svt11:measurements))
               (= token (strcat "M" (itoa number))))
        number))))

(defun svt13:set-row (index replacement / old row n)
  (setq old (nth (1- index) svt11:measurements) n 0)
  (setq svt11:measurements
    (mapcar '(lambda (row) (setq n (1+ n)) (if (= n index) replacement row))
            svt11:measurements)
        svt11:job nil svt15:confirmation nil)
  old)

(defun svt13:updated-row (row value confidence status previous)
  (list (car row) (cadr row) (caddr row) value (nth 4 row) confidence status previous))

(defun svt13:apply-change (index operation value / row next raw confidence status previous)
  (setq row (nth (1- index) svt11:measurements)
        raw (nth 3 row) confidence (nth 5 row) status (nth 6 row) previous (nth 7 row))
  (cond
    ((and (= operation "correct") (svt11:positive-decimal value))
     (setq next (svt13:updated-row row value confidence status previous)))
    ((and (= operation "confidence") value)
     (setq previous (if (= value "locked") (if (equal confidence "locked") previous confidence) nil)
           next (svt13:updated-row row raw value status previous)))
    ((member operation '("disable" "delete"))
     (setq next (svt13:updated-row row raw confidence operation previous)))
    ((and (= operation "restore") status)
     (setq next (svt13:updated-row row raw confidence nil previous))))
  (if (and next (not (equal next row)))
    (progn
      (svt13:set-row index next)
      (setq svt13:history (append svt13:history (list (list index operation row next))))
      (svt13:notes)
      t)))

(defun svt13:edit (/ index operation value)
  (cond
    ((not (svt11:current-p)) (princ "\nRun SVNEW on an unchanged millimetre source rectangle first."))
    ((not (setq index (svt13:index))) (princ "\nUnknown measurement ID."))
    (t
     (initget "Correct Disable Delete Restore Confidence")
     (if (setq operation (getkword "\nEdit [Correct/Disable/Delete/Restore/Confidence]: "))
       (progn
         (setq operation (strcase operation t))
         (cond
           ((= operation "correct")
            (setq value (getstring t "\nCorrected positive millimetres: ")))
           ((= operation "confidence")
            (setq value (svt13:confidence "\nConfidence [Normal/High/Low/Locked]: "))))
         (if (svt13:apply-change index operation value)
           (princ "\nUpdated. The previous observation remains in history.")
           (princ "\nNo change recorded."))))))
  (princ))

(defun svt13:lock (/ index row action value)
  (cond
    ((not (svt11:current-p)) (princ "\nRun SVNEW on an unchanged millimetre source rectangle first."))
    ((not (setq index (svt13:index))) (princ "\nUnknown measurement ID."))
    (t
     (setq row (nth (1- index) svt11:measurements))
     (initget "Lock Unlock")
     (setq action (getkword "\nConstraint [Lock/Unlock]: "))
     (cond
       ((equal action "Lock") (setq value "locked"))
       ((and (equal action "Unlock") (equal (nth 5 row) "locked"))
        (setq value (if (nth 7 row) (nth 7 row) "normal"))))
     (if (svt13:apply-change index "confidence" value)
       (princ "\nUpdated constraint. Solve again to refresh the preview.")
       (princ "\nNo change recorded."))))
  (princ))

(defun svt13:status-json (row)
  (if (nth 6 row) (svt11:json-string (nth 6 row)) "\"active\""))

(defun svt13:write-state (stream / index row sep event)
  (write-line ",\"measurement_records\":[" stream)
  (setq index 0)
  (foreach row svt11:measurements
    (if (> index 0) (write-line "," stream))
    (setq index (1+ index))
    (write-line (svt11:measurement-json index row) stream))
  (write-line "],\"measurement_status\":{" stream)
  (setq index 0)
  (foreach row svt11:measurements
    (setq index (1+ index))
    (if (nth 6 row)
      (progn
        (if sep (write-line "," stream))
        (write-line (strcat "\"M" (itoa index) "\":" (svt13:status-json row)) stream)
        (setq sep t))))
  (write-line "},\"measurement_history\":[" stream)
  (setq sep nil)
  (foreach event svt13:history
    (if sep (write-line "," stream))
    (setq index (car event))
    (write-line
      (strcat "{\"operation\":" (svt11:json-string (cadr event))
              ",\"before\":" (svt11:measurement-json index (caddr event))
              ",\"before_status\":" (svt13:status-json (caddr event))
              ",\"after\":" (svt11:measurement-json index (nth 3 event))
              ",\"after_status\":" (svt13:status-json (nth 3 event)) "}") stream)
    (setq sep t))
  (write-line "]" stream))

(defun svt13:glyph (char / pattern strokes result index)
  (setq pattern
    (cdr (assoc char '(("0" 0 1 2 3 4 5) ("1" 1 2) ("2" 0 1 6 4 3)
                      ("3" 0 1 6 2 3) ("4" 5 6 1 2) ("5" 0 5 6 2 3)
                      ("6" 0 5 6 4 2 3) ("7" 0 1 2) ("8" 0 1 2 3 4 5 6)
                      ("9" 0 1 2 3 5 6) ("." 7) ("R" 0 1 4 5 6 8))))
        strokes '(((0 2) (1 2)) ((1 2) (1 1)) ((1 1) (1 0)) ((1 0) (0 0))
                  ((0 0) (0 1)) ((0 1) (0 2)) ((0 1) (1 1)) ((0 0) (0.15 0))
                  ((0.45 1) (1 0))))
  (foreach index pattern (setq result (cons (nth index strokes) result)))
  result)

(defun svt13:label (origin text size / cursor column char stroke start end)
  (setq cursor 1 column 0.0)
  (while (<= cursor (strlen text))
    (setq char (substr text cursor 1))
    (foreach stroke (svt13:glyph char)
      (setq start (car stroke) end (cadr stroke))
      (grdraw (list (+ (car origin) (* size (+ column (car start))))
                    (+ (cadr origin) (* size (cadr start))) (caddr origin))
              (list (+ (car origin) (* size (+ column (car end))))
                    (+ (cadr origin) (* size (cadr end))) (caddr origin))
              2 0))
    (setq cursor (1+ cursor) column (+ column 1.5))))

(defun svt13:notes (/ row p1 p2 center size key seen count)
  (if (svt11:current-p)
    (progn
      (redraw)
      (setq size (* 5.0 (/ (getvar "VIEWSIZE") (cadr (getvar "SCREENSIZE")))))
      (foreach row svt11:measurements
        (if (not (nth 6 row))
          (progn
            (setq p1 (cdr (assoc (cadr row) svt11:refs))
                  p2 (cdr (assoc (caddr row) svt11:refs))
                  center (trans (mapcar '(lambda (a b) (/ (+ a b) 2.0)) p1 p2) 0 1)
                  key (list (cadr row) (caddr row))
                  count (if (assoc key seen) (1+ (cdr (assoc key seen))) 1)
                  seen (cons (cons key count) seen))
            (svt13:label (list (car center) (+ (cadr center) (* size 3 count)) (caddr center))
                         (strcat "R" (nth 3 row)) size))))
      (princ "\nYellow R marks show current field readings in millimetres from this session."))
    (princ "\nRun SVNEW on an unchanged millimetre source rectangle first."))
  (princ))

(defun svt13:install (/ name conflicts)
  (cond
    ((not svt11:installed) (princ "\nLoad the T11 rectangle adapter before the T13 editor."))
    ((not svt13:installed)
     (foreach name '("SVE" "SVLOCK" "SVNOTE")
       (if (or (getcname (strcat "_" name)) (getcname name)
               (car (atoms-family 1 (list (strcat "C:" name)))))
         (setq conflicts (cons name conflicts))))
     (if conflicts
       (progn (princ "\nSurvey Solver editor commands already in use: ") (prin1 (reverse conflicts)))
       (progn
         (eval '(defun c:SVE () (svt13:edit)))
         (eval '(defun c:SVLOCK () (svt13:lock)))
         (eval '(defun c:SVNOTE () (svt13:notes)))
         (setq svt13:installed t)
         (princ "\nSurvey Solver editor prototype loaded.")))))
  (princ))

(svt13:install)
